"""Quem vê o quê: setor da pessoa, nível e abas liberadas (PLANO_MESTRE, seção 4).

- `master` (papel owner) vê e altera todos os setores.
- `admin` de Desenvolvimento trabalha como dev: vê todas as áreas de todos os setores.
- Os demais (admin de outro setor e usuário, inclusive o de Desenvolvimento) só veem as abas
  deles no próprio setor, e nunca alteram agente.
- As abas de cada setor ficam em `areas/catalog.py` (`SECTOR_TABS`). Cada pessoa pode ter as
  suas (`account_states.tabs`); sem escolha, vale o padrão do setor: a linha de
  `sector_area_access` ou, sem linha, só `DEFAULT_TABS` (Chamados) (decisão de 12/12/2026).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from ..areas.catalog import DEFAULT_TABS, SECTOR_TABS, active_sectors, sector_label
from ..auth.local import DEV, LocalAccounts
from ..auth.store import AuthStore, Principal
from ..errors import AuthorizationError, ForgeError
from ..storage.sql import SqlRepository

__all__ = ["DEFAULT_TABS", "SectorAccess", "SectorRuleError", "Viewer"]


class SectorRuleError(ForgeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Viewer:
    """Pessoa autenticada com o setor e o nível já resolvidos no banco."""

    principal: Principal
    sector: str | None
    master: bool
    developer: bool  # master ou admin de Desenvolvimento: vê todas as áreas
    tabs: tuple[str, ...]
    job_role: str = "colaborador"  # gerente, subgerente ou colaborador
    level: str = "usuario"  # master, admin ou usuario

    @property
    def identity_id(self) -> str:
        return self.principal.identity_id

    @property
    def manages_users(self) -> bool:
        return self.level in ("master", "admin")


def _now() -> str:
    return datetime.now(UTC).isoformat()


class SectorAccess:
    def __init__(self, repo: SqlRepository, store: AuthStore, accounts: LocalAccounts):
        self._repo = repo
        self._store = store
        self._accounts = accounts

    def _enabled_set(self, sector: str) -> set[str]:
        """Padrão do setor: a escolha gravada pelo master ou, sem linha, `DEFAULT_TABS`."""
        return set(self._accounts.sector_tabs(sector))

    def enabled_tabs(self, sector: str) -> tuple[str, ...]:
        return self._accounts.sector_tabs(sector)

    def viewer(self, principal: Principal) -> Viewer:
        self._store.require_session(principal)
        ident = principal.identity_id
        if not self._accounts.is_active(ident):
            raise AuthorizationError("forbidden")
        level = self._accounts.level_of(ident)
        sector = self._accounts.sector_of(ident)
        master = level == "master"
        developer = master or (level == "admin" and sector == DEV)
        tabs = () if developer or sector is None else self._accounts.effective_tabs(ident)
        return Viewer(principal, sector, master, developer, tabs, self._accounts.job_role_of(ident), level)

    def require_tab(self, principal: Principal, tab: str, sector: str | None = None) -> Viewer:
        """Pessoa com acesso à aba `tab` do setor `sector` (padrão: o próprio setor).

        Master e admin de Desenvolvimento veem as abas de todos os setores.
        """
        viewer = self.viewer(principal)
        if viewer.developer:
            return viewer
        target = sector or viewer.sector
        if viewer.sector is None or target != viewer.sector or tab not in viewer.tabs:
            self._repo.record_audit(viewer.identity_id, "auth.denied", f"tab:{target}/{tab}", "error: forbidden")
            raise AuthorizationError("forbidden")
        return viewer

    def overview(self, owner: Principal) -> dict:
        self._store.require(owner, "owner")
        sectors = []
        # Setor fora de uso (Jurídico) não aparece na orquestração.
        for sector, _label in active_sectors():
            if sector not in SECTOR_TABS:
                continue
            on = self._enabled_set(sector)
            sectors.append({
                "id": sector,
                "label": sector_label(sector),
                "tabs": [
                    {"id": tab, "label": label, "enabled": tab in on}
                    for tab, label in SECTOR_TABS[sector]
                ],
            })
        return {"sectors": sectors}

    def set_tab(self, owner: Principal, sector: str, tab: str, enabled: bool) -> dict:
        if sector not in SECTOR_TABS or tab not in {t for t, _ in SECTOR_TABS[sector]}:
            raise SectorRuleError("invalid_tab")
        ts = _now()
        with self._store.authorized(owner, "owner") as tx:
            exists = tx.execute(
                "SELECT 1 FROM sector_area_access WHERE sector = ? AND tab = ?", (sector, tab),
            ).fetchall()
            if exists:
                tx.execute(
                    "UPDATE sector_area_access SET enabled = ?, updated_at = ?, updated_by = ? "
                    "WHERE sector = ? AND tab = ?",
                    (1 if enabled else 0, ts, owner.identity_id, sector, tab),
                )
            else:
                tx.execute(
                    "INSERT INTO sector_area_access (sector, tab, enabled, updated_at, updated_by) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (sector, tab, 1 if enabled else 0, ts, owner.identity_id),
                )
            tx.audit(owner.identity_id, "sector.access", f"tab:{sector}/{tab}", f"ok: enabled={bool(enabled)}")
        return self.overview(owner)

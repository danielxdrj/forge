"""Quem vê o quê: setor da pessoa, nível e abas liberadas (PLANO_MESTRE, seção 4).

- `master` (papel owner) vê e altera todos os setores.
- Usuário de setor só vê as abas liberadas do próprio setor, e nunca altera agente.
- As abas de cada setor ficam em `areas/catalog.py` (`SECTOR_TABS`). Sem linha em
  `sector_area_access`, a aba está liberada; o master liga e desliga pela orquestração.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from ..areas.catalog import SECTOR_TABS, SECTORS, sector_label
from ..auth.local import LocalAccounts
from ..auth.store import AuthStore, Principal
from ..errors import AuthorizationError, ForgeError
from ..storage.sql import SqlRepository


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
    developer: bool  # editor ou owner: trabalha na área de Desenvolvimento
    tabs: tuple[str, ...]

    @property
    def identity_id(self) -> str:
        return self.principal.identity_id


def _now() -> str:
    return datetime.now(UTC).isoformat()


class SectorAccess:
    def __init__(self, repo: SqlRepository, store: AuthStore, accounts: LocalAccounts):
        self._repo = repo
        self._store = store
        self._accounts = accounts

    def _disabled(self, sector: str) -> set[str]:
        rows = self._repo.fetch(
            "SELECT tab FROM sector_area_access WHERE sector = ? AND enabled = 0", (sector,),
        )
        return {row[0] for row in rows}

    def enabled_tabs(self, sector: str) -> tuple[str, ...]:
        off = self._disabled(sector)
        return tuple(tab for tab, _label in SECTOR_TABS.get(sector, ()) if tab not in off)

    def viewer(self, principal: Principal) -> Viewer:
        self._store.require_session(principal)
        ident = principal.identity_id
        if not self._accounts.is_active(ident):
            raise AuthorizationError("forbidden")
        master = self._store.has_role(ident, "owner")
        developer = master or self._store.has_role(ident, "editor")
        sector = self._accounts.sector_of(ident)
        tabs = () if developer or sector is None else self.enabled_tabs(sector)
        return Viewer(principal, sector, master, developer, tabs)

    def require_tab(self, principal: Principal, tab: str, sector: str | None = None) -> Viewer:
        """Pessoa com acesso à aba `tab` do setor `sector` (padrão: o próprio setor).

        Quem é de Desenvolvimento (editor ou owner) vê as abas de todos os setores.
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
        for sector, _label in SECTORS:
            if sector not in SECTOR_TABS:
                continue
            off = self._disabled(sector)
            sectors.append({
                "id": sector,
                "label": sector_label(sector),
                "tabs": [
                    {"id": tab, "label": label, "enabled": tab not in off}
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

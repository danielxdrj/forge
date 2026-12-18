"""Chamados entre setores.

- Destino `ti`: fica só no Forge, na fila do TI.
- Destino `desenvolvimento`: quem abre escolhe o sistema; o dev recebe e clica em "Criar issue".
  Só então a issue nasce no repositório daquele sistema e entra no backlog (Project 13).
  Nada é escrito no GitHub sem esse clique (AGENTS.md).
- Quem pode abrir para quem: Desenvolvimento e TI abrem para qualquer outro setor em uso (o TI
  controla as pendências dele com cada setor e pede ao Desenvolvimento, inclusive mudanças no Forge);
  os demais setores abrem para o TI e para o Desenvolvimento. Setor fora de uso (Jurídico) não é
  destino nem origem de chamado novo.
- Na Cobrança, só gerente e subgerente abrem chamado; o resto do setor acompanha (decisão de
  12/12/2026). O master pode abrir em nome de qualquer setor em uso.
- Só o setor de destino (ou o master) muda o status.
"""
from __future__ import annotations

import os
import tempfile
from datetime import UTC, datetime

from ..areas.catalog import active_sectors, is_active, planned_for, sector_label
from ..auth.store import AuthStore
from ..draft.template import ASSIGNEE
from ..errors import AuthorizationError, DraftError, ForgeError
from ..logging import redact
from ..sectors.access import Viewer
from ..storage.seed import ORG
from ..storage.sql import SqlRepository

TARGETS = ("ti", "desenvolvimento")
STATUSES = ("aberto", "em_andamento", "resolvido", "sem_acao", "nao_era_problema")
OPEN_STATUSES = ("aberto", "em_andamento")
# Repositório do próprio Forge (fora da organização dos sistemas da empresa).
FORGE_REPO = "danielxdrj/forge"
# Sistema escolhido por quem abre o chamado -> repositório (dono/nome) onde a issue é criada.
SYSTEMS: dict[str, tuple[str, str]] = {
    "feb": ("Sistema FEB", f"{ORG}/sistema-feb-monolith"),
    "cob": ("Sistema COB (Cobrança)", f"{ORG}/sistema-cobranca-monolith"),
    "gestao": ("Sistema Gestão", f"{ORG}/sistema-gestao-monolith"),
    "forge": ("Forge", FORGE_REPO),
}
# Setores que abrem chamado para qualquer outro setor.
OPEN_TO_ALL = ("desenvolvimento", "ti")
# Setores em que só a gerência abre chamado, e as funções que contam como gerência.
LEAD_ONLY = ("cobranca",)
LEAD_ROLES = ("gerente", "subgerente")
OTHER_ITEM = "Outro"
MAX_TITLE = 160
MAX_DESCRIPTION = 4000
MAX_ITEM = 120
COLUMNS = (
    "id, origin_sector, target, system, item, title, description, status, created_by, "
    "created_by_login, created_at, updated_at, updated_by, issue_url, issue_repo"
)


class TicketError(ForgeError):
    def __init__(self, code: str, hint: str = ""):
        super().__init__(code if not hint else f"{code}: {hint}")
        self.code = code
        self.hint = hint


def _now() -> str:
    return datetime.now(UTC).isoformat()


def targets_for(sector: str | None) -> tuple[str, ...]:
    if sector in OPEN_TO_ALL:
        # Desenvolvimento e TI falam com qualquer outro setor.
        return tuple(sid for sid, _label in active_sectors() if sid != sector)
    return TARGETS if sector else ()


def can_open_from(viewer: Viewer, origin: str | None) -> bool:
    """A pessoa pode abrir chamado em nome de `origin`? (setor em uso; na Cobrança, só a gerência)."""
    if not origin or not is_active(origin):
        return False
    if viewer.master:
        return True
    if origin != viewer.sector:
        return False
    return origin not in LEAD_ONLY or viewer.job_role in LEAD_ROLES


def _view(row) -> dict:
    (tid, origin, target, system, item, title, description, status, created_by, login,
     created_at, updated_at, _updated_by, issue_url, issue_repo) = row
    return {
        "id": tid,
        "origin_sector": origin,
        "origin_label": sector_label(origin),
        "target": target,
        "target_label": sector_label(target),
        "system": system,
        "system_label": SYSTEMS[system][0] if system in SYSTEMS else "",
        "item": item,
        "title": title,
        "description": description,
        "status": status,
        "created_by": created_by,
        "created_by_login": login,
        "created_at": created_at,
        "updated_at": updated_at,
        "issue_url": issue_url,
        "issue_repo": issue_repo,
    }


class TicketService:
    def __init__(self, repo: SqlRepository, store: AuthStore, gh=None):
        self._repo = repo
        self._store = store
        self._gh = gh

    # --- leitura ---

    def _items_for(self, sector: str) -> list[str]:
        """O que pode ter dado ruim: as automações do setor (ativas e planejadas) e "Outro"."""
        rows = self._repo.fetch("SELECT name FROM agents WHERE sector = ? ORDER BY lower(name)", (sector,))
        names = [row[0] for row in rows]
        names += [agent.name for agent in planned_for(sector) if agent.name not in names]
        return names + [OTHER_ITEM]

    def _origin(self, viewer: Viewer, sector: str | None) -> str | None:
        """Setor em nome de quem o chamado é aberto: o da pessoa, ou outro se ela for master."""
        if not sector or sector == viewer.sector:
            return viewer.sector
        if not viewer.master or not is_active(sector):
            raise AuthorizationError("forbidden")
        return sector

    def options(self, viewer: Viewer, sector: str | None = None) -> dict:
        sector = self._origin(viewer, sector) or ""
        return {
            "targets": [{"id": t, "label": sector_label(t)} for t in targets_for(sector or None)],
            "systems": [{"id": key, "label": label} for key, (label, _repo) in SYSTEMS.items()],
            "items": self._items_for(sector) if sector else [OTHER_ITEM],
            "statuses": list(STATUSES),
        }

    def _can_handle(self, viewer: Viewer, target: str) -> bool:
        if viewer.master:
            return True
        # Quem é do setor de destino trata o chamado (inclui o usuário de Desenvolvimento).
        if target == "desenvolvimento" and viewer.developer:
            return True
        return viewer.sector == target

    def board(self, viewer: Viewer, sector: str | None = None) -> dict:
        """Chamados de um setor: os que ele abriu e, se for TI ou Desenvolvimento, os que recebeu.

        Só o master olha um setor que não é o dele.
        """
        sector = sector or viewer.sector
        if not sector:
            raise AuthorizationError("forbidden")
        if sector != viewer.sector and not viewer.master:
            raise AuthorizationError("forbidden")
        sent = self._repo.fetch(
            f"SELECT {COLUMNS} FROM tickets WHERE origin_sector = ? ORDER BY id DESC LIMIT 200", (sector,),
        )
        received = self._repo.fetch(
            f"SELECT {COLUMNS} FROM tickets WHERE target = ? ORDER BY id DESC LIMIT 300", (sector,),
        )
        received_views = [_view(row) for row in received]
        counts = {status: 0 for status in STATUSES}
        for item in received_views:
            counts[item["status"]] += 1
        return {
            "sector": sector,
            "sector_label": sector_label(sector),
            "sent": [_view(row) for row in sent],
            "received": received_views,
            "counts": counts,
            "can_handle": self._can_handle(viewer, sector),
            "can_open": can_open_from(viewer, sector),
            "lead_only": sector in LEAD_ONLY,
            "on_behalf": sector != viewer.sector,
            "options": self.options(viewer, sector),
        }

    def _load(self, ticket_id: int) -> dict:
        rows = self._repo.fetch(f"SELECT {COLUMNS} FROM tickets WHERE id = ?", (int(ticket_id),))
        if not rows:
            raise TicketError("not_found")
        return _view(rows[0])

    # --- escrita ---

    def create(self, viewer: Viewer, payload: dict) -> dict:
        if not isinstance(payload, dict):
            raise TicketError("invalid_json")
        # O master pode abrir em nome de outro setor; a autoria continua sendo a dele.
        origin = self._origin(viewer, str(payload.get("origin") or "").strip() or None)
        if not origin:
            raise AuthorizationError("forbidden")
        if not can_open_from(viewer, origin):
            raise TicketError("lead_only" if origin in LEAD_ONLY else "sector_inactive")
        target = str(payload.get("target") or "").strip()
        if target not in targets_for(origin):
            raise TicketError("invalid_target")
        system = str(payload.get("system") or "").strip()
        if target == "desenvolvimento":
            if system not in SYSTEMS:
                raise TicketError("invalid_system")
        else:
            system = ""
        title = " ".join(str(payload.get("title") or "").split())
        if not title or len(title) > MAX_TITLE:
            raise TicketError("invalid_title")
        description = str(payload.get("description") or "").strip()
        if len(description) > MAX_DESCRIPTION:
            raise TicketError("invalid_description")
        item = " ".join(str(payload.get("item") or "").split())[:MAX_ITEM] or OTHER_ITEM
        ts = _now()
        with self._store.authorized(viewer.principal, None) as tx:
            row = tx.execute(
                "INSERT INTO tickets (origin_sector, target, system, item, title, description, status, "
                "created_by, created_by_login, created_at, updated_at, updated_by) "
                "VALUES (?, ?, ?, ?, ?, ?, 'aberto', ?, ?, ?, ?, ?) RETURNING id",
                (origin, target, system, item, redact(title), redact(description),
                 viewer.identity_id, viewer.principal.login, ts, ts, viewer.identity_id),
            ).fetchone()
            ticket_id = row[0]
            tx.audit(
                viewer.identity_id, "ticket.create", f"ticket:{ticket_id}",
                f"ok: origin={origin} target={target} system={system or '-'}",
            )
        return self._load(ticket_id)

    def set_status(self, viewer: Viewer, ticket_id: int, status: str) -> dict:
        if status not in STATUSES:
            raise TicketError("invalid_status")
        ticket = self._load(ticket_id)
        if not self._can_handle(viewer, ticket["target"]):
            raise AuthorizationError("forbidden")
        with self._store.authorized(viewer.principal, None) as tx:
            tx.execute(
                "UPDATE tickets SET status = ?, updated_at = ?, updated_by = ? WHERE id = ?",
                (status, _now(), viewer.identity_id, int(ticket_id)),
            )
            tx.audit(viewer.identity_id, "ticket.status", f"ticket:{ticket_id}", f"ok: status={status}")
        return self._load(ticket_id)

    def create_issue(self, viewer: Viewer, ticket_id: int) -> dict:
        """O dev confirma o recebimento: cria a issue no repositório do sistema e põe no backlog.

        É a única escrita no GitHub deste módulo, e só acontece por este clique explícito.
        """
        self._store.require(viewer.principal, "editor")
        ticket = self._load(ticket_id)
        if ticket["target"] != "desenvolvimento":
            raise TicketError("not_development")
        if ticket["issue_url"]:
            raise TicketError("issue_exists")
        if ticket["system"] not in SYSTEMS:
            raise TicketError("invalid_system")
        if self._gh is None:
            raise DraftError("gh_missing")
        repo = SYSTEMS[ticket["system"]][1]
        body = self._issue_body(ticket)
        fd, path = tempfile.mkstemp(prefix="forge-chamado-", suffix=".md")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(body)
            ref = self._gh.create_issue(repo, ticket["title"], path, ASSIGNEE)
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        with self._store.authorized(viewer.principal, "editor") as tx:
            tx.execute(
                "UPDATE tickets SET issue_url = ?, issue_repo = ?, status = ?, updated_at = ?, updated_by = ? "
                "WHERE id = ?",
                (ref.url, repo, "em_andamento" if ticket["status"] == "aberto" else ticket["status"],
                 _now(), viewer.identity_id, int(ticket_id)),
            )
            tx.audit(viewer.identity_id, "ticket.issue", f"ticket:{ticket_id}", f"ok: repo={repo} issue={ref.number}")
        board = "ok"
        try:
            self._gh.preflight()
            self._gh.add_to_project(ref.url)
        except DraftError as exc:
            # A issue já existe; o backlog pode ser ajustado à mão. O chamado guarda o link.
            board = exc.code
            self._repo.record_audit(viewer.identity_id, "ticket.board", f"ticket:{ticket_id}", f"error: {exc.code}")
        return {**self._load(ticket_id), "board": board}

    @staticmethod
    def _issue_body(ticket: dict) -> str:
        description = ticket["description"] or "(sem descrição)"
        return "\n".join([
            f"## Chamado #{ticket['id']} — {ticket['origin_label']}",
            "",
            f"- **Sistema:** {ticket['system_label']}",
            f"- **O que deu ruim:** {ticket['item']}",
            f"- **Aberto em:** {ticket['created_at'][:10]}",
            "",
            "### Descrição",
            "",
            redact(description),
            "",
            "_Issue criada pelo Forge a partir de um chamado, depois da confirmação de quem recebeu._",
            "",
        ])

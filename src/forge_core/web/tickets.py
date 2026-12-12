"""Rotas /api/tickets: chamados entre setores."""
from __future__ import annotations

import json

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ..errors import AuthorizationError, DraftError
from ..tickets.service import TicketError, TicketService


def register_ticket_routes(app: FastAPI, tickets: TicketService, *, json_error, need_ticket_viewer):
    """`need_ticket_viewer(request, sector)` devolve o `Viewer` com a aba Chamados liberada."""

    def _rule(exc: TicketError) -> JSONResponse:
        status = {"not_found": 404, "issue_exists": 409, "lead_only": 403, "sector_inactive": 403}.get(exc.code, 400)
        return json_error(status, exc.code)

    def _draft(exc: DraftError) -> JSONResponse:
        status = {"gh_missing": 503, "gh_not_logged": 503}.get(exc.code, 502)
        return json_error(status, exc.code, hint=exc.hint or None)

    async def _body(request: Request) -> dict | None:
        try:
            data = await request.json()
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError):
            return None
        return data if isinstance(data, dict) else None

    @app.get("/api/tickets")
    def api_tickets(request: Request, sector: str = ""):
        viewer = need_ticket_viewer(request, sector or None)
        if isinstance(viewer, JSONResponse):
            return viewer
        try:
            return tickets.board(viewer, sector or None)
        except AuthorizationError:
            return json_error(403, "forbidden")

    @app.post("/api/tickets")
    async def api_create_ticket(request: Request):
        viewer = need_ticket_viewer(request, None)
        if isinstance(viewer, JSONResponse):
            return viewer
        body = await _body(request)
        if body is None:
            return json_error(400, "invalid_json")
        try:
            return tickets.create(viewer, body)
        except TicketError as exc:
            return _rule(exc)
        except AuthorizationError:
            return json_error(403, "forbidden")

    @app.post("/api/tickets/{ticket_id}/status")
    async def api_ticket_status(request: Request, ticket_id: int):
        viewer = need_ticket_viewer(request, None)
        if isinstance(viewer, JSONResponse):
            return viewer
        body = await _body(request)
        if body is None:
            return json_error(400, "invalid_json")
        try:
            return tickets.set_status(viewer, ticket_id, str(body.get("status") or ""))
        except TicketError as exc:
            return _rule(exc)
        except AuthorizationError:
            return json_error(403, "forbidden")

    @app.post("/api/tickets/{ticket_id}/issue")
    def api_ticket_issue(request: Request, ticket_id: int):
        viewer = need_ticket_viewer(request, None)
        if isinstance(viewer, JSONResponse):
            return viewer
        try:
            return tickets.create_issue(viewer, ticket_id)
        except TicketError as exc:
            return _rule(exc)
        except DraftError as exc:
            return _draft(exc)
        except AuthorizationError:
            return json_error(403, "forbidden")

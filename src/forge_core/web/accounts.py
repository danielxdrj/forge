"""Rotas de conta local (ADR-018): login por senha, troca de senha, usuários e abas por setor."""
from __future__ import annotations

import json

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ..auth.local import AccountError, LocalAccounts
from ..errors import AuthenticationError, AuthorizationError
from ..sectors.access import SectorAccess, SectorRuleError

_ACCOUNT_STATUS = {
    "not_found": 404,
    "email_taken": 409,
    "last_master": 409,
    "cannot_change_self": 409,
    "tabs_beyond_own": 403,
}


def register_account_routes(
    app: FastAPI,
    accounts: LocalAccounts,
    access: SectorAccess,
    *,
    json_error,
    current_principal,
    need_principal,
    need_owner,
    open_session_response,
    client_ip,
    audit,
):
    """`current_principal(request)` devolve a pessoa logada mesmo com troca de senha pendente;
    `need_principal(request)` exige a senha já trocada."""

    async def _body(request: Request) -> dict | None:
        try:
            data = await request.json()
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError):
            return None
        return data if isinstance(data, dict) else None

    def _account_error(exc: AccountError) -> JSONResponse:
        return json_error(_ACCOUNT_STATUS.get(exc.code, 400), exc.code)

    @app.post("/api/auth/login/password")
    async def api_login_password(request: Request):
        body = await _body(request)
        if body is None:
            return json_error(400, "invalid_json")
        try:
            return open_session_response(
                lambda expires: accounts.authenticate(
                    body.get("email"), body.get("password"), ip=client_ip(request), expires_at=expires,
                ),
            )
        except AuthenticationError as exc:
            code = "locked" if str(exc) == "locked" else "invalid_credentials"
            return json_error(429 if code == "locked" else 401, code)

    @app.post("/api/auth/password")
    async def api_change_password(request: Request):
        principal = current_principal(request)
        if principal is None:
            return json_error(401, "invalid_session")
        body = await _body(request)
        if body is None:
            return json_error(400, "invalid_json")
        try:
            accounts.change_password(principal, body.get("current"), body.get("new"))
        except AccountError as exc:
            return _account_error(exc)
        except (AuthenticationError, AuthorizationError):
            return json_error(401, "invalid_session")
        return {"status": "ok"}

    def _user_call(request: Request, call):
        """Rotas de usuários: quem pode o quê é decidido no serviço (`auth.local.may_manage`)."""
        principal = need_principal(request)
        if isinstance(principal, JSONResponse):
            return principal
        try:
            return call(principal)
        except AccountError as exc:
            return _account_error(exc)
        except (AuthenticationError, AuthorizationError):
            return json_error(403, "forbidden")

    @app.get("/api/users")
    def api_list_users(request: Request, sector: str | None = None):
        return _user_call(request, lambda p: {
            "users": accounts.list_users(p, sector or None), "scope": accounts.manage_scope(p),
        })

    @app.post("/api/users")
    async def api_create_user(request: Request):
        body = await _body(request)
        if body is None:
            return json_error(400, "invalid_json")
        return _user_call(request, lambda p: accounts.create_account(
            p,
            email=body.get("email"),
            name=body.get("name") or "",
            sector=str(body.get("sector") or ""),
            level=str(body.get("level") or "usuario"),
            job_role=str(body.get("job_role") or "colaborador"),
            password=body.get("password"),
            tabs=body.get("tabs"),
        ))

    @app.post("/api/users/{identity_id}/state")
    async def api_user_state(request: Request, identity_id: str):
        body = await _body(request)
        if body is None:
            return json_error(400, "invalid_json")
        active = body.get("active")
        return _user_call(request, lambda p: accounts.set_state(
            p, identity_id,
            sector=str(body["sector"]) if body.get("sector") else None,
            active=bool(active) if isinstance(active, bool) else None,
            job_role=str(body["job_role"]) if body.get("job_role") else None,
        ))

    @app.post("/api/users/{identity_id}/level")
    async def api_user_level(request: Request, identity_id: str):
        body = await _body(request)
        if body is None:
            return json_error(400, "invalid_json")
        return _user_call(request, lambda p: accounts.set_level(p, identity_id, str(body.get("level") or "")))

    @app.post("/api/users/{identity_id}/tabs")
    async def api_user_tabs(request: Request, identity_id: str):
        """Abas da pessoa. `{"tabs": null}` volta ao padrão do setor."""
        body = await _body(request)
        if body is None or "tabs" not in body:
            return json_error(400, "invalid_json")
        return _user_call(request, lambda p: accounts.set_tabs(p, identity_id, body.get("tabs")))

    @app.post("/api/users/{identity_id}/password")
    async def api_user_password(request: Request, identity_id: str):
        body = await _body(request)
        if body is None:
            return json_error(400, "invalid_json")

        def _reset(p):
            accounts.reset_password(p, identity_id, body.get("password"))
            return {"status": "ok"}
        return _user_call(request, _reset)

    @app.post("/api/users/{identity_id}/remove")
    def api_user_remove(request: Request, identity_id: str):
        def _remove(p):
            accounts.remove(p, identity_id)
            return {"status": "ok"}
        return _user_call(request, _remove)

    @app.get("/api/sectors/access")
    def api_sector_access(request: Request):
        principal = need_owner(request)
        if isinstance(principal, JSONResponse):
            return principal
        return access.overview(principal)

    @app.post("/api/sectors/access")
    async def api_set_sector_access(request: Request):
        principal = need_owner(request)
        if isinstance(principal, JSONResponse):
            return principal
        body = await _body(request)
        if body is None or not isinstance(body.get("enabled"), bool):
            return json_error(400, "invalid_json")
        try:
            return access.set_tab(principal, str(body.get("sector") or ""), str(body.get("tab") or ""), body["enabled"])
        except SectorRuleError as exc:
            return json_error(400, exc.code)
        except AuthorizationError:
            return json_error(403, "forbidden")

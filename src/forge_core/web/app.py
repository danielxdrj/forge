"""API JSON FastAPI (ADR-017). Sem HTML: a UI está no forge_frontend."""
from __future__ import annotations

import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from ..agent_catalog.service import AgentCatalogService
from ..ai_settings import AiSettings, SettingsError
from ..auth.github import DeviceFlow, DeviceFlowError, Transport, UrllibTransport
from ..auth.local import LocalAccounts
from ..auth.store import AuthStore, Principal
from ..config import Settings
from ..connections.probes import ConnectionProbes
from ..connections.service import ConnectionService
from ..connections.vault import ConnectionsVault
from ..errors import AuthenticationError, AuthorizationError, DraftError
from ..graphs.context import ContextGraph
from ..graphs.indexer import GraphIndexer
from ..investigations.service import AGENT_NAME as INVESTIGATION_AGENT_NAME
from ..investigations.service import InvestigationService
from ..issues.delete import IssueDeleteService
from ..issues.importer import CompletedIssueImporter
from ..logging import redact
from ..notes.service import NoteService
from ..obsidian.vault import ObsidianVault
from ..radar.service import AGENT_NAME as RADAR_AGENT_NAME
from ..radar.service import RadarScheduler, RadarService
from ..sectors.access import SectorAccess
from ..storage.sql import SqlRepository
from ..tickets.service import TicketService
from .accounts import register_account_routes
from .agents import register_agent_catalog_routes
from .ai_settings import register_ai_settings_routes
from .areas import register_area_routes
from .connections import register_connection_routes
from .context_graph import register_context_graph_routes
from .graphs import register_graph_routes
from .investigations import register_investigation_routes
from .issue_delete import register_issue_delete_routes
from .issues import register_issue_import_routes
from .notes import register_note_routes
from .obsidian import register_obsidian_routes
from .pending import PendingLogin, PendingStore
from .radar import register_radar_routes
from .security import (
    CSRF_COOKIE,
    CSRF_HEADER,
    DEVICE_COOKIE,
    SECURITY_HEADERS,
    SESSION_COOKIE,
    csrf_ok,
    effective_host,
    host_allowed,
    new_token,
    peer_is_trusted,
    require_editor,
    require_owner,
    roles_of,
    session_expires_at,
)
from .tasks import WebTaskService
from .tickets import register_ticket_routes

_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class GenerateIn(BaseModel):
    repo: str
    context: str


class DraftFieldsIn(BaseModel):
    tipo: str = ""
    prioridade: str = ""
    size: str = ""
    body_md: str | None = None


class ConfirmIn(BaseModel):
    preview_hash: str = Field(min_length=1, max_length=128)


def create_app(
    repo: SqlRepository,
    settings: Settings,
    *,
    transport: Transport | None = None,
    monotonic: Callable[[], float] | None = None,
    wall: Callable[[], str] | None = None,
    provider=None,
    gh=None,
    drafts_dir: Path | None = None,
    vault: ConnectionsVault | None = None,
    probes: ConnectionProbes | None = None,
    obsidian: ObsidianVault | None = None,
    graph_indexer: GraphIndexer | None = None,
    issue_importer: CompletedIssueImporter | None = None,
    investigation_provider=None,
    radar_provider=None,
) -> FastAPI:
    if not settings.github_client_id:
        raise ValueError("FORGE_GITHUB_CLIENT_ID é obrigatória para o painel web")
    clock_mono = monotonic or time.monotonic
    clock_wall = wall or (lambda: datetime.now(UTC).isoformat())
    flow = DeviceFlow(settings.github_client_id, transport or UrllibTransport(), clock=clock_mono)
    store = AuthStore(repo, verify=flow.identity, clock=clock_wall)
    pending = PendingStore(clock_mono)
    from ..tasks.service import TaskService

    tasks = TaskService(repo)
    panel = WebTaskService(
        repo, tasks, provider, gh, drafts_dir=drafts_dir, graph_dir=settings.graph_dir,
        graph_prompt_max_nodes=settings.graph_prompt_max_nodes,
        graph_prompt_max_chars=settings.graph_prompt_max_chars,
    )
    accounts = LocalAccounts(repo, store, clock=clock_wall)
    access = SectorAccess(repo, store, accounts)
    tickets = TicketService(repo, store, gh)
    connections_vault = vault if vault is not None else ConnectionsVault.from_env()
    connections = ConnectionService(repo, store, connections_vault, probes)
    notes = NoteService(repo, store)
    issue_delete = IssueDeleteService(repo, store, gh)
    agent_catalog = AgentCatalogService(repo, store)
    ai_settings = AiSettings(repo, store)
    investigations = InvestigationService(
        repo, store, provider=investigation_provider, gh=gh, ai_settings=ai_settings, graph_dir=settings.graph_dir,
        graph_prompt_max_nodes=settings.graph_prompt_max_nodes,
        graph_prompt_max_chars=settings.graph_prompt_max_chars,
        claude_max_turns=settings.claude_max_turns,
    )
    radar = RadarService(repo, store, settings, gh=gh, provider=radar_provider, ai_settings=ai_settings)
    radar_scheduler = RadarScheduler(radar, settings)
    obsidian_vault = obsidian if obsidian is not None else ObsidianVault.from_settings(settings)
    issues = issue_importer if issue_importer is not None else CompletedIssueImporter(
        repo, settings, gh=gh,
    )
    graphs = graph_indexer if graph_indexer is not None else GraphIndexer(
        repo, settings, gh=gh, on_poll=lambda reason: issues.run(reason=reason),
    )
    context_graph = ContextGraph(repo, settings, obsidian_vault)
    app = FastAPI(title="Forge", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.repo = repo
    app.state.store = store
    app.state.settings = settings
    app.state.require_editor = require_editor
    app.state.panel = panel
    app.state.connections = connections
    app.state.notes = notes
    app.state.obsidian = obsidian_vault
    app.state.graphs = graphs
    app.state.context_graph = context_graph
    app.state.issues = issues
    app.state.investigations = investigations
    app.state.issue_delete = issue_delete
    app.state.agent_catalog = agent_catalog
    app.state.radar = radar
    app.state.ai_settings = ai_settings
    app.state.radar_scheduler = radar_scheduler
    app.state.accounts = accounts
    app.state.access = access
    app.state.tickets = tickets

    def _audit(actor: str, action: str, target: str, result: str) -> None:
        repo.record_audit(actor, action, target, redact(result))

    def _cookie_kw(*, httponly: bool) -> dict:
        return {
            "httponly": httponly,
            "samesite": "strict",
            "path": "/",
            "secure": settings.cookie_secure,
        }

    def _set_csrf(response: Response, token: str) -> None:
        response.set_cookie(
            CSRF_COOKIE, token, max_age=settings.session_ttl_seconds, **_cookie_kw(httponly=False)
        )

    def _principal(request: Request) -> Principal | None:
        raw = request.cookies.get(SESSION_COOKIE)
        if not raw:
            return None
        try:
            principal = store.resolve_session(raw)
        except AuthenticationError:
            return None
        # Conta desativada pelo master não entra, nem com sessão nova do GitHub.
        return principal if accounts.is_active(principal.identity_id) else None

    def _json_error(status: int, code: str, **extra) -> JSONResponse:
        payload = {"error": code, **{k: v for k, v in extra.items() if v not in (None, "", [])}}
        resp = JSONResponse(payload, status_code=status)
        for key, value in SECURITY_HEADERS.items():
            resp.headers[key] = value
        return resp

    def _draft_error(exc: DraftError) -> JSONResponse:
        code = exc.code
        status = {
            "diff_changed": 409,
            "draft_published": 409,
            "draft_cancelled": 409,
            "draft_missing": 404,
            "task_missing": 404,
            "provider_missing": 503,
            "gh_missing": 503,
            "gh_not_logged": 503,
            "busy": 409,
            "cursor_cli_missing": 503,
            "claude_cli_missing": 503,
            "claude_cli_error": 502,
            "provider_error": 502,
            "forbidden": 403,
        }.get(code, 400)
        extra = {}
        if exc.fields:
            extra["fields"] = list(exc.fields)
        if exc.hint:
            extra["hint"] = exc.hint
        return _json_error(status, code, **extra)

    def _apply_session_cookie(response: Response, session_token: str) -> None:
        response.set_cookie(
            SESSION_COOKIE, session_token, max_age=settings.session_ttl_seconds, **_cookie_kw(httponly=True)
        )

    def _delete_auth_cookies(response: Response) -> None:
        kw = {
            "path": "/",
            "samesite": "strict",
            "httponly": True,
            "secure": settings.cookie_secure,
        }
        response.delete_cookie(SESSION_COOKIE, **kw)
        response.delete_cookie(DEVICE_COOKIE, **kw)

    def _start_device() -> tuple[dict, str, int]:
        dc = flow.start()
        browser_id = new_token()
        pending.put(
            browser_id,
            PendingLogin(device=dc, started=clock_mono(), last_poll=0.0, interval=float(dc.interval)),
        )
        _audit("anon:web", "auth.web_login_start", "web", "ok")
        body = {
            "status": "pending",
            "user_code": dc.user_code,
            "verification_uri": dc.verification_uri,
            "expires_in": dc.expires_in,
        }
        return body, browser_id, dc.expires_in

    def _poll_device(browser_id: str | None, link_to: Principal | None = None) -> tuple[dict, str | None]:
        """Devolve (corpo JSON, token de sessão ou None). Token GitHub não sai daqui.

        Com `link_to`, o token só serve para ler a identidade e gravar o vínculo da conta
        (Configurações › GitHub). Nenhuma sessão é aberta e o token é descartado.
        """
        item = pending.get(browser_id) if browser_id else None
        if item is None:
            return {"status": "idle"}, None
        now = clock_mono()
        if now >= item.started + item.device.expires_in:
            pending.pop(browser_id)
            _audit("anon:web", "auth.web_login_fail", "web", "error: expired")
            return {"status": "expired"}, None
        if item.last_poll and now < item.last_poll + item.interval:
            return {
                "status": "pending",
                "user_code": item.device.user_code,
                "verification_uri": item.device.verification_uri,
            }, None
        item.last_poll = now
        try:
            attempt = flow.poll_once(item.device)
        except DeviceFlowError as exc:
            pending.pop(browser_id)
            _audit("anon:web", "auth.web_login_fail", "web", f"error: {exc.code}")
            return {"status": exc.code}, None
        if attempt.slow_down:
            item.interval += 5.0
        if not attempt.token:
            return {
                "status": "pending",
                "user_code": item.device.user_code,
                "verification_uri": item.device.verification_uri,
            }, None
        github_token = attempt.token
        if link_to is not None:
            try:
                ident = flow.identity(github_token)
                linked = accounts.link_github(link_to, ident.github_id, ident.login)
            except (AuthenticationError, AuthorizationError, DeviceFlowError):
                pending.pop(browser_id)
                return {"status": "error"}, None
            finally:
                github_token = None
                attempt = None
            pending.pop(browser_id)
            return {"status": "linked", "github": linked}, None
        try:
            expires = session_expires_at(settings.session_ttl_seconds, clock_wall)
            principal, session_token = store.open_session(github_token, expires_at=expires)
        finally:
            github_token = None
            attempt = None
        pending.pop(browser_id)
        _audit(principal.identity_id, "auth.web_login_ok", f"session:{principal.session_id}", "ok")
        return {"status": "authorized", "login": principal.login}, session_token

    def _do_logout(request: Request, response: Response) -> None:
        principal = _principal(request)
        if principal is not None:
            try:
                store.revoke_session(principal)
            except (AuthenticationError, AuthorizationError):
                _audit(principal.identity_id, "auth.web_logout", f"session:{principal.session_id}", "error: invalid")
            else:
                _audit(principal.identity_id, "auth.web_logout", f"session:{principal.session_id}", "ok")
        _delete_auth_cookies(response)

    def _need_principal(request: Request) -> Principal | JSONResponse:
        principal = _principal(request)
        if principal is None:
            return _json_error(401, "invalid_session")
        if accounts.must_change(principal.identity_id):
            return _json_error(403, "password_change_required")
        return principal

    def _client_ip(request: Request) -> str:
        peer = request.client.host if request.client else ""
        if settings.trust_forwarded and peer_is_trusted(peer, settings.trusted_proxies):
            real = (request.headers.get("x-real-ip") or "").strip()
            if real:
                return real
        return peer or ""

    def _open_session_response(authenticate) -> JSONResponse:
        """Abre a sessão com `authenticate(expires_at)` e devolve a resposta já com o cookie."""
        expires = session_expires_at(settings.session_ttl_seconds, clock_wall)
        principal, session_token = authenticate(expires)
        _audit(principal.identity_id, "auth.web_login_ok", f"session:{principal.session_id}", "ok: local")
        response = JSONResponse({
            "status": "authorized",
            "login": principal.login,
            "must_change": accounts.must_change(principal.identity_id),
        })
        _apply_session_cookie(response, session_token)
        return response

    def _need_viewer(request: Request, tab: str, sector: str | None = None):
        """Pessoa com a aba `tab` liberada no setor (ou de Desenvolvimento, que vê todos)."""
        principal = _need_principal(request)
        if isinstance(principal, JSONResponse):
            return principal
        try:
            return access.require_tab(principal, tab, sector)
        except (AuthenticationError, AuthorizationError):
            return _json_error(403, "forbidden")

    def _need_agent_reader(request: Request):
        """(pessoa, setor): setor None para Desenvolvimento; o setor da pessoa para os demais."""
        viewer = _need_viewer(request, "agentes")
        if isinstance(viewer, JSONResponse):
            return viewer
        return viewer.principal, (None if viewer.developer else viewer.sector)

    def _need_ticket_viewer(request: Request, sector: str | None):
        viewer = _need_viewer(request, "chamados")
        if isinstance(viewer, JSONResponse):
            return viewer
        if sector and sector != viewer.sector and not viewer.master:
            return _json_error(403, "forbidden")
        return viewer

    def _tab_denied(principal: Principal, tabs: tuple[str, ...] | None) -> bool:
        """Usuário de Desenvolvimento (ex.: dev júnior) tem o papel editor, mas só usa as abas dele.

        `tabs=None`: rota de conta, liberada para qualquer pessoa de Desenvolvimento.
        """
        if tabs is None or accounts.level_of(principal.identity_id) != "usuario":
            return False
        mine = accounts.effective_tabs(principal.identity_id)
        if any(tab in mine for tab in tabs):
            return False
        _audit(principal.identity_id, "auth.denied", "tab:desenvolvimento/" + "|".join(tabs or ("-",)), "error: forbidden")
        return True

    def _need_editor(request: Request, *tabs: str, any_tab: bool = False) -> Principal | JSONResponse:
        principal = _need_principal(request)
        if isinstance(principal, JSONResponse):
            return principal
        try:
            principal = require_editor(store, principal)
        except AuthorizationError:
            return _json_error(403, "forbidden")
        if _tab_denied(principal, None if any_tab else tabs):
            return _json_error(403, "forbidden")
        return principal

    def _need_owner(request: Request) -> Principal | JSONResponse:
        principal = _need_principal(request)
        if isinstance(principal, JSONResponse):
            return principal
        try:
            return require_owner(store, principal)
        except AuthorizationError:
            return _json_error(403, "forbidden")

    def _need_editor_or_owner(request: Request, *tabs: str) -> Principal | JSONResponse:
        """Pessoa de Desenvolvimento. Sem `tabs`, o usuário de Desenvolvimento fica de fora."""
        principal = _need_principal(request)
        if isinstance(principal, JSONResponse):
            return principal
        ident = principal.identity_id
        if not (store.has_role(ident, "editor") or store.has_role(ident, "owner")):
            return _json_error(403, "forbidden")
        if _tab_denied(principal, tabs):
            return _json_error(403, "forbidden")
        return principal

    def _dev_tabs(*tabs: str):
        """Guarda de um grupo de rotas: libera o usuário de Desenvolvimento que tem uma destas abas."""
        return lambda request: _need_editor_or_owner(request, *tabs)

    # A tela de Investigação lista as conexões para escolher a fonte.
    _need_connection_reader = _dev_tabs("investigacao")

    @app.middleware("http")
    async def _secure(request: Request, call_next):
        peer = request.client.host if request.client else None
        host = effective_host(
            request.headers.get("host", ""),
            request.headers.get("x-forwarded-host"),
            peer,
            trust_forwarded=settings.trust_forwarded,
            trusted_proxies=settings.trusted_proxies,
        )
        if not host_allowed(host, settings.web_hosts):
            _audit("anon:web", "auth.host_rejected", "web", "error: host")
            return _json_error(400, "host_rejected")
        token = request.cookies.get(CSRF_COOKIE) or new_token()
        request.state.csrf_token = token
        if request.method not in _SAFE_METHODS:
            submitted = request.headers.get(CSRF_HEADER)
            if not csrf_ok(request.cookies.get(CSRF_COOKIE), submitted):
                _audit("anon:web", "auth.csrf", "web", "error: csrf")
                return _json_error(403, "csrf")
        response = await call_next(request)
        for key, value in SECURITY_HEADERS.items():
            response.headers.setdefault(key, value)
        if "access-control-allow-origin" in response.headers:
            del response.headers["access-control-allow-origin"]
        _set_csrf(response, request.state.csrf_token)
        raw_session = request.cookies.get(SESSION_COOKIE)
        if raw_session:
            try:
                principal = store.resolve_session(raw_session)
                store.touch_session(principal, settings.session_ttl_seconds)
                response.set_cookie(
                    SESSION_COOKIE, raw_session, max_age=settings.session_ttl_seconds,
                    **_cookie_kw(httponly=True),
                )
            except AuthenticationError:
                pass
        return response

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.post("/api/auth/login/start")
    def api_login_start(request: Request):
        try:
            body, browser_id, expires_in = _start_device()
        except DeviceFlowError as exc:
            _audit("anon:web", "auth.web_login_fail", "web", f"error: {exc.code}")
            return _json_error(400, exc.code)
        response = JSONResponse(body)
        response.set_cookie(DEVICE_COOKIE, browser_id, max_age=expires_in, **_cookie_kw(httponly=True))
        return response

    @app.get("/api/auth/login/status")
    def api_login_status(request: Request):
        body, session_token = _poll_device(request.cookies.get(DEVICE_COOKIE))
        response = JSONResponse(body)
        if session_token:
            _apply_session_cookie(response, session_token)
            response.delete_cookie(
                DEVICE_COOKIE,
                path="/",
                samesite="strict",
                httponly=True,
                secure=settings.cookie_secure,
            )
        return response

    @app.get("/api/auth/whoami")
    def api_whoami(request: Request):
        principal = _principal(request)
        if principal is None:
            return _json_error(401, "invalid_session")
        profile = accounts.profile(principal.identity_id)
        roles = roles_of(store, principal.identity_id)
        try:
            viewer = access.viewer(principal)
        except (AuthenticationError, AuthorizationError):
            viewer = None
        developer = bool(viewer and viewer.developer)
        return {
            "login": principal.login,
            "identity": principal.identity_id,
            "roles": roles,
            "email": profile["email"],
            "name": profile["name"],
            "local": profile["local"],
            "level": profile["level"],
            "sector": profile["sector"],
            "developer": developer,
            "tabs": list(viewer.tabs) if viewer and not developer else [],
            "manages_users": bool(viewer and viewer.manages_users),
            "must_change": profile["must_change"],
            "github": profile["github"],
        }

    @app.post("/api/auth/github/link/start")
    def api_github_link_start(request: Request):
        principal = _need_editor(request, any_tab=True)
        if isinstance(principal, JSONResponse):
            return principal
        try:
            body, browser_id, expires_in = _start_device()
        except DeviceFlowError as exc:
            return _json_error(400, exc.code)
        response = JSONResponse(body)
        response.set_cookie(DEVICE_COOKIE, browser_id, max_age=expires_in, **_cookie_kw(httponly=True))
        return response

    @app.get("/api/auth/github/link/status")
    def api_github_link_status(request: Request):
        principal = _need_editor(request, any_tab=True)
        if isinstance(principal, JSONResponse):
            return principal
        body, _none = _poll_device(request.cookies.get(DEVICE_COOKIE), link_to=principal)
        response = JSONResponse(body)
        if body.get("status") == "linked":
            response.delete_cookie(
                DEVICE_COOKIE, path="/", samesite="strict", httponly=True, secure=settings.cookie_secure,
            )
        return response

    @app.post("/api/auth/logout")
    def api_logout(request: Request):
        response = JSONResponse({"status": "ok"})
        _do_logout(request, response)
        return response

    @app.get("/api/repos")
    def api_repos(request: Request):
        principal = _need_editor(request, "tarefas")
        if isinstance(principal, JSONResponse):
            return principal
        return {"repos": panel.list_repos(principal)}

    @app.get("/api/board/fields")
    def api_board_fields(request: Request):
        principal = _need_editor(request, "tarefas")
        if isinstance(principal, JSONResponse):
            return principal
        try:
            return panel.board_fields(principal)
        except DraftError as exc:
            return _draft_error(exc)

    @app.post("/api/tasks/generate")
    def api_generate(request: Request, body: GenerateIn):
        principal = _need_editor(request, "tarefas")
        if isinstance(principal, JSONResponse):
            return principal
        try:
            return panel.generate(principal, body.repo, body.context)
        except DraftError as exc:
            return _draft_error(exc)

    @app.post("/api/tasks/{task_id}/draft")
    def api_update_draft(request: Request, task_id: str, body: DraftFieldsIn):
        principal = _need_editor(request, "tarefas")
        if isinstance(principal, JSONResponse):
            return principal
        try:
            return panel.update_fields(
                principal, task_id, body.tipo, body.prioridade, body.size, body_md=body.body_md,
            )
        except DraftError as exc:
            return _draft_error(exc)

    @app.post("/api/tasks/{task_id}/confirm")
    def api_confirm(request: Request, task_id: str, body: ConfirmIn):
        principal = _need_editor(request, "tarefas")
        if isinstance(principal, JSONResponse):
            return principal
        try:
            return panel.confirm(principal, task_id, body.preview_hash)
        except DraftError as exc:
            return _draft_error(exc)

    @app.post("/api/tasks/{task_id}/discard")
    def api_discard(request: Request, task_id: str):
        principal = _need_editor(request, "tarefas")
        if isinstance(principal, JSONResponse):
            return principal
        try:
            return panel.discard(principal, task_id)
        except DraftError as exc:
            return _draft_error(exc)

    @app.get("/api/tasks")
    def api_list_tasks(request: Request):
        principal = _need_editor(request, "tarefas")
        if isinstance(principal, JSONResponse):
            return principal
        try:
            return panel.list_tasks(principal)
        except DraftError as exc:
            return _draft_error(exc)

    @app.get("/api/tasks/{task_id}/detail")
    def api_task_detail(request: Request, task_id: str):
        principal = _need_editor(request, "tarefas")
        if isinstance(principal, JSONResponse):
            return principal
        try:
            return panel.task_detail(principal, task_id)
        except DraftError as exc:
            return _draft_error(exc)

    register_account_routes(
        app,
        accounts,
        access,
        json_error=_json_error,
        current_principal=_principal,
        need_principal=_need_principal,
        need_owner=_need_owner,
        open_session_response=_open_session_response,
        client_ip=_client_ip,
        audit=_audit,
    )
    register_ticket_routes(app, tickets, json_error=_json_error, need_ticket_viewer=_need_ticket_viewer)
    register_connection_routes(
        app,
        connections,
        json_error=_json_error,
        need_principal=_need_principal,
        need_owner=_need_owner,
        need_reader=_need_connection_reader,
    )
    register_note_routes(
        app,
        notes,
        json_error=_json_error,
        need_editor_or_owner=_dev_tabs("investigacao", "teia"),
        gh=gh,
    )
    register_obsidian_routes(
        app,
        obsidian_vault,
        json_error=_json_error,
        need_editor_or_owner=_dev_tabs("teia"),
    )
    register_graph_routes(
        app,
        graphs,
        json_error=_json_error,
        need_editor_or_owner=_dev_tabs("teia"),
        need_owner=_need_owner,
        audit=_audit,
    )
    register_context_graph_routes(
        app,
        context_graph,
        json_error=_json_error,
        need_editor_or_owner=_dev_tabs("teia"),
    )
    register_issue_import_routes(
        app,
        issues,
        json_error=_json_error,
        need_editor_or_owner=_dev_tabs("investigacao", "teia"),
        need_owner=_need_owner,
        audit=_audit,
        graph_dir=settings.graph_dir,
    )
    register_investigation_routes(
        app,
        investigations,
        json_error=_json_error,
        need_editor_or_owner=_dev_tabs("investigacao"),
        panel=panel,
    )
    register_issue_delete_routes(
        app,
        issue_delete,
        json_error=_json_error,
        need_owner=_need_owner,
    )
    register_ai_settings_routes(
        app,
        ai_settings,
        json_error=_json_error,
        need_editor_or_owner=_dev_tabs("agentes", "investigacao"),
        need_owner=_need_owner,
        on_change=radar.sync_agent,
    )
    register_radar_routes(
        app,
        radar,
        json_error=_json_error,
        need_editor_or_owner=_dev_tabs("agentes"),
    )
    register_area_routes(app, need_principal=_need_principal)
    def _agent_config(principal: Principal, agent: dict) -> dict | None:
        """Configuração própria do agente. Hoje só o Radar de prioridades tem."""
        view = ai_settings.view(principal)
        if agent.get("name") == INVESTIGATION_AGENT_NAME:
            return {"kind": "investigation", **view["investigation"], "models": view["models"],
                    "server_engine": view["server_engine"], "api": view["api"], "can_edit": view["can_edit"]}
        if agent.get("name") != RADAR_AGENT_NAME:
            return None
        return {
            "kind": "radar",
            **view["radar"],
            "models": view["models"],
            "server_engine": view["server_engine"],
            "api": view["api"],
            "can_edit": view["can_edit"],
            "timezone": settings.radar_timezone,
        }

    def _save_agent_config(principal: Principal, agent: dict, body: dict):
        use = "investigation" if agent.get("name") == INVESTIGATION_AGENT_NAME else "radar"
        if use == "investigation":
            body = {k: v for k, v in body.items() if k in ("engine", "model")}
        try:
            ai_settings.update(principal, {use: body})
        except SettingsError as exc:
            return _json_error(400, exc.code, hint=exc.hint or None)
        radar.sync_agent()
        investigations.ensure_agent()
        return _agent_config(principal, agent)

    register_agent_catalog_routes(
        app,
        agent_catalog,
        json_error=_json_error,
        need_editor_or_owner=_need_editor_or_owner,
        need_agent_reader=_need_agent_reader,
        need_owner=_need_owner,
        agent_config=_agent_config,
        save_agent_config=_save_agent_config,
    )

    return app

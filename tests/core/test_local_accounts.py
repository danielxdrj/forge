"""Login por e-mail e senha, usuários, acesso por setor e chamados (ADR-018).

As senhas são geradas a cada execução: nenhuma senha fica no repositório.
"""
from __future__ import annotations

import io
import secrets

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient
from test_web_agents import HOST, _h, _settings

from forge_core.auth import local
from forge_core.auth.cli import run as auth_run
from forge_core.auth.local import LocalAccounts, hash_password, verify_password
from forge_core.auth.store import AuthStore
from forge_core.draft.github_gh import IssueRef
from forge_core.errors import DraftError
from forge_core.storage import open_repository
from forge_core.storage.seed import seed_allowed_repos
from forge_core.web.app import create_app
from forge_core.web.security import CSRF_COOKIE

MASTER = "desenvolvimento@forge.test"
LOGIN_URL = "/api/auth/login/password"


@pytest.fixture(autouse=True)
def _fast_scrypt(monkeypatch):
    monkeypatch.setattr(local, "_SCRYPT_N", 2 ** 10)
    monkeypatch.setattr(local, "_DUMMY_HASH", hash_password(secrets.token_urlsafe(16)))


def _pw() -> str:
    return secrets.token_urlsafe(12)


class FakeGh:
    def __init__(self, board_error: str = ""):
        self.created: list[tuple] = []
        self.added: list[str] = []
        self.bodies: list[str] = []
        self._board_error = board_error

    def preflight(self):
        if self._board_error:
            raise DraftError(self._board_error)

    def create_issue(self, repo, title, body_path, assignee):
        with open(body_path, encoding="utf-8") as handle:
            self.bodies.append(handle.read())
        self.created.append((repo, title))
        return IssueRef(77, f"https://github.com/{repo}/issues/77", title, "OPEN")

    def add_to_project(self, url):
        self.added.append(url)
        return "PVTI_x"


class World:
    def __init__(self, tmp_path, gh=None):
        settings = _settings(tmp_path)
        self.repo = open_repository(settings.database_url)
        seed_allowed_repos(self.repo)
        self.accounts = LocalAccounts(self.repo, AuthStore(self.repo))
        self.gh = gh or FakeGh()
        self.app = create_app(self.repo, settings, gh=self.gh)
        self.passwords: dict[str, str] = {}
        self.add(MASTER, "desenvolvimento", "master")

    def add(self, email, sector, level="usuario", job_role="colaborador"):
        self.passwords[email] = _pw()
        return self.accounts.create_from_cli(
            email=email, name=email.split("@")[0], sector=sector, level=level, job_role=job_role,
            password=self.passwords[email],
        )

    def client(self):
        client = TestClient(self.app, base_url="http://127.0.0.1:8090")
        client.get("/api/health", headers=HOST)
        return client

    def try_login(self, email, password):
        client = self.client()
        res = client.post(
            LOGIN_URL, headers=_h(client.cookies.get(CSRF_COOKIE)), json={"email": email, "password": password},
        )
        return client, res

    def login(self, email, password=None):
        client, res = self.try_login(email, password or self.passwords[email])
        assert res.status_code == 200, res.text
        return client, client.cookies.get(CSRF_COOKIE)


def _post(client, csrf, url, payload=None):
    return client.post(url, headers=_h(csrf), json=payload if payload is not None else {})


def test_hash_is_salted_and_verifies():
    password = _pw()
    first, second = hash_password(password), hash_password(password)
    assert first != second and password not in first
    assert verify_password(password, first)
    assert not verify_password(password + "x", first)
    assert not verify_password(password, "lixo")


def test_login_ok_and_same_answer_for_wrong_password_and_unknown_email(tmp_path):
    world = World(tmp_path)
    client, wrong = world.try_login(MASTER, _pw())
    _other, unknown = world.try_login("ninguem@forge.test", _pw())
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.json()["error"] == "invalid_credentials"
    assert client.get("/api/auth/whoami", headers=HOST).status_code == 401
    client, _ = world.login(MASTER)
    who = client.get("/api/auth/whoami", headers=HOST).json()
    assert who["email"] == MASTER and who["level"] == "master" and who["sector"] == "desenvolvimento"
    assert who["developer"] is True and who["must_change"] is False


def test_password_is_never_stored_or_audited_in_clear(tmp_path):
    world = World(tmp_path)
    world.login(MASTER)
    world.try_login(MASTER, _pw())
    password = world.passwords[MASTER]
    for table in ("local_credentials", "audit_log", "login_attempts", "local_accounts"):
        for row in world.repo.fetch("SELECT * FROM " + table):
            assert password not in " ".join(str(col) for col in row), table
    attempts = world.repo.fetch("SELECT email_key FROM login_attempts")
    assert attempts and all(MASTER not in str(row[0]) for row in attempts)


def test_lock_after_repeated_failures(tmp_path):
    world = World(tmp_path)
    for _ in range(local.MAX_FAILURES_EMAIL):
        assert world.try_login(MASTER, _pw())[1].status_code == 401
    _client, locked = world.try_login(MASTER, world.passwords[MASTER])
    assert locked.status_code == 429 and locked.json()["error"] == "locked"


def test_master_creates_user_who_must_change_password_first(tmp_path):
    world = World(tmp_path)
    master, csrf = world.login(MASTER)
    provisional = _pw()
    created = _post(master, csrf, "/api/users", {
        "email": "TI@forge.test", "name": "TI", "sector": "ti", "level": "usuario", "password": provisional,
    })
    assert created.status_code == 200, created.text
    assert created.json()["email"] == "ti@forge.test"
    again = _post(master, csrf, "/api/users", {"email": "ti@forge.test", "sector": "ti", "password": _pw()})
    assert again.status_code == 409 and again.json()["error"] == "email_taken"
    weak = _post(master, csrf, "/api/users", {"email": "x@forge.test", "sector": "ti", "password": "123"})
    assert weak.status_code == 400
    # master só existe em Desenvolvimento
    bad = _post(master, csrf, "/api/users", {
        "email": "y@forge.test", "sector": "ti", "level": "master", "password": _pw(),
    })
    assert bad.status_code == 400

    user, ucsrf = world.login("ti@forge.test", provisional)
    assert user.get("/api/auth/whoami", headers=HOST).json()["must_change"] is True
    blocked = user.get("/api/tickets", headers=HOST)
    assert blocked.status_code == 403 and blocked.json()["error"] == "password_change_required"
    new = _pw()
    wrong = _post(user, ucsrf, "/api/auth/password", {"current": _pw(), "new": new})
    assert wrong.status_code == 400
    changed = _post(user, ucsrf, "/api/auth/password", {"current": provisional, "new": new})
    assert changed.status_code == 200, changed.text
    assert user.get("/api/tickets", headers=HOST).status_code == 200
    assert world.try_login("ti@forge.test", provisional)[1].status_code == 401
    world.login("ti@forge.test", new)


def test_only_master_manages_users_and_sectors(tmp_path):
    world = World(tmp_path)
    world.add("cobranca@forge.test", "cobranca", job_role="gerente")
    user, csrf = world.login("cobranca@forge.test")
    assert user.get("/api/users", headers=HOST).status_code == 403
    assert _post(user, csrf, "/api/users", {
        "email": "z@forge.test", "sector": "cobranca", "password": _pw(),
    }).status_code == 403
    assert user.get("/api/sectors/access", headers=HOST).status_code == 403
    assert _post(user, csrf, "/api/sectors/access", {
        "sector": "cobranca", "tab": "agentes", "enabled": True,
    }).status_code == 403
    for url in ("/api/tasks", "/api/repos", "/api/connections", "/api/investigations"):
        assert user.get(url, headers=HOST).status_code == 403, url


def test_deactivated_user_loses_session_and_login(tmp_path):
    world = World(tmp_path)
    ident = world.add("ti@forge.test", "ti")
    user, _ = world.login("ti@forge.test")
    master, csrf = world.login(MASTER)
    assert _post(master, csrf, f"/api/users/{ident}/state", {"active": False}).status_code == 200
    assert user.get("/api/auth/whoami", headers=HOST).status_code == 401
    assert world.try_login("ti@forge.test", world.passwords["ti@forge.test"])[1].status_code == 401
    listed = {u["email"]: u for u in master.get("/api/users", headers=HOST).json()["users"]}
    assert listed["ti@forge.test"]["active"] is False


def test_master_reset_forces_change_and_last_master_is_protected(tmp_path):
    world = World(tmp_path)
    ident = world.add("ti@forge.test", "ti")
    master, csrf = world.login(MASTER)
    provisional = _pw()
    assert _post(master, csrf, f"/api/users/{ident}/password", {"password": provisional}).status_code == 200
    user, _ = world.login("ti@forge.test", provisional)
    assert user.get("/api/auth/whoami", headers=HOST).json()["must_change"] is True
    me = master.get("/api/auth/whoami", headers=HOST).json()["identity"]
    demote = _post(master, csrf, f"/api/users/{me}/level", {"level": "usuario"})
    assert demote.status_code == 409


def _agent(master, csrf, name, sector):
    res = _post(master, csrf, "/api/agents", {
        "name": name, "scope": "development", "description": "x", "sector": sector,
    })
    assert res.status_code == 200, res.text
    return res.json()["id"]


def test_sector_user_reads_only_own_agents_and_changes_nothing(tmp_path):
    world = World(tmp_path)
    world.add("cobranca@forge.test", "cobranca", job_role="gerente")
    master, csrf = world.login(MASTER)
    mine = _agent(master, csrf, "fechamento", "cobranca")
    other = _agent(master, csrf, "backups", "ti")
    # Agentes não vem liberada por padrão: o master libera para o setor.
    _post(master, csrf, "/api/sectors/access", {"sector": "cobranca", "tab": "agentes", "enabled": True})
    user, ucsrf = world.login("cobranca@forge.test")
    for url in ("/api/agents", "/api/agents?sector=ti"):
        names = [a["name"] for a in user.get(url, headers=HOST).json()["agents"]]
        assert names == ["fechamento"], url
    detail = user.get(f"/api/agents/{mine}", headers=HOST)
    assert detail.status_code == 200 and detail.json()["read_only"] is True
    assert user.get(f"/api/agents/{other}", headers=HOST).status_code in (403, 404)
    assert _post(user, ucsrf, f"/api/agents/{mine}", {"status": "paused"}).status_code == 403
    assert _post(user, ucsrf, "/api/agents", {"name": "novo", "scope": "development"}).status_code == 403


def test_sector_starts_with_only_chamados(tmp_path):
    world = World(tmp_path)
    world.add("ti@forge.test", "ti")
    user, _ = world.login("ti@forge.test")
    assert user.get("/api/auth/whoami", headers=HOST).json()["tabs"] == ["chamados"]
    assert user.get("/api/tickets", headers=HOST).status_code == 200
    assert user.get("/api/agents", headers=HOST).status_code == 403
    master, _csrf = world.login(MASTER)
    overview = master.get("/api/sectors/access", headers=HOST).json()
    for sector in overview["sectors"]:
        on = [t["id"] for t in sector["tabs"] if t["enabled"]]
        assert on == ["chamados"], sector["id"]


def test_master_grants_and_revokes_tab_and_server_enforces_it(tmp_path):
    world = World(tmp_path)
    world.add("cobranca@forge.test", "cobranca", job_role="gerente")
    master, csrf = world.login(MASTER)
    user, _ = world.login("cobranca@forge.test")
    assert "agentes" not in user.get("/api/auth/whoami", headers=HOST).json()["tabs"]
    on = _post(master, csrf, "/api/sectors/access", {"sector": "cobranca", "tab": "agentes", "enabled": True})
    assert on.status_code == 200, on.text
    assert "agentes" in user.get("/api/auth/whoami", headers=HOST).json()["tabs"]
    assert user.get("/api/agents", headers=HOST).status_code == 200
    off = _post(master, csrf, "/api/sectors/access", {"sector": "cobranca", "tab": "agentes", "enabled": False})
    assert off.status_code == 200, off.text
    cobranca = next(s for s in off.json()["sectors"] if s["id"] == "cobranca")
    assert {t["id"]: t["enabled"] for t in cobranca["tabs"]}["agentes"] is False
    assert "agentes" not in user.get("/api/auth/whoami", headers=HOST).json()["tabs"]
    assert user.get("/api/agents", headers=HOST).status_code == 403
    assert user.get("/api/tickets", headers=HOST).status_code == 200
    bad = _post(master, csrf, "/api/sectors/access", {"sector": "cobranca", "tab": "nao-existe", "enabled": True})
    assert bad.status_code == 400
    _post(master, csrf, "/api/sectors/access", {"sector": "cobranca", "tab": "agentes", "enabled": True})
    assert user.get("/api/agents", headers=HOST).status_code == 200


def test_ticket_targets_by_sector(tmp_path):
    world = World(tmp_path)
    world.add("ti@forge.test", "ti")
    world.add("cobranca@forge.test", "cobranca", job_role="gerente")
    master, mcsrf = world.login(MASTER)
    ti, tcsrf = world.login("ti@forge.test")
    jur, jcsrf = world.login("cobranca@forge.test")
    base = {"title": "Algo parou", "description": "detalhe", "item": "Outro"}
    to_dev = {**base, "target": "desenvolvimento"}
    # Desenvolvimento abre para qualquer setor, menos para si mesmo.
    assert _post(master, mcsrf, "/api/tickets", {**to_dev, "system": "feb"}).status_code == 400
    assert _post(master, mcsrf, "/api/tickets", {**base, "target": "ti"}).status_code == 200
    to_jur = _post(master, mcsrf, "/api/tickets", {**base, "target": "cobranca"})
    assert to_jur.status_code == 200 and to_jur.json()["target"] == "cobranca"
    # Cobrança não abre para o Financeiro.
    assert _post(jur, jcsrf, "/api/tickets", {**base, "target": "financeiro"}).status_code == 400
    # TI abre para qualquer outro setor (pendências dele com cada um), menos para si mesmo.
    assert _post(ti, tcsrf, "/api/tickets", {**base, "target": "ti"}).status_code == 400
    ti_to_fin = _post(ti, tcsrf, "/api/tickets", {**base, "target": "financeiro"})
    assert ti_to_fin.status_code == 200 and ti_to_fin.json()["system"] == ""
    # Para o Desenvolvimento, precisa dizer o sistema.
    no_system = _post(ti, tcsrf, "/api/tickets", to_dev)
    assert no_system.status_code == 400 and no_system.json()["error"] == "invalid_system"
    assert _post(ti, tcsrf, "/api/tickets", {**to_dev, "system": "gestao"}).status_code == 200
    # Demais setores abrem para os dois.
    assert _post(jur, jcsrf, "/api/tickets", {**base, "target": "ti"}).status_code == 200
    sent = _post(jur, jcsrf, "/api/tickets", {**to_dev, "system": "cob"})
    assert sent.status_code == 200 and sent.json()["status"] == "aberto"
    assert _post(jur, jcsrf, "/api/tickets", {**base, "title": "", "target": "ti"}).status_code == 400

    jur_board = jur.get("/api/tickets", headers=HOST).json()
    assert len(jur_board["sent"]) == 2 and [t["id"] for t in jur_board["received"]] == [to_jur.json()["id"]]
    # Quem recebeu responde: o Cobrança muda a situação do chamado que o Desenvolvimento abriu para ele.
    assert jur_board["can_handle"] is True
    answered = _post(jur, jcsrf, f"/api/tickets/{to_jur.json()['id']}/status", {"status": "resolvido"})
    assert answered.status_code == 200 and answered.json()["status"] == "resolvido"
    assert [t["id"] for t in jur_board["options"]["targets"]] == ["ti", "desenvolvimento"]
    assert jur.get("/api/tickets?sector=ti", headers=HOST).status_code == 403
    ti_board = ti.get("/api/tickets", headers=HOST).json()
    assert len(ti_board["received"]) == 2 and ti_board["can_handle"] is True and len(ti_board["sent"]) == 2
    assert [t["id"] for t in ti_board["options"]["targets"]] == ["desenvolvimento", "financeiro", "cobranca"]
    assert "forge" in [s["id"] for s in ti_board["options"]["systems"]]
    dev_board = master.get("/api/tickets", headers=HOST).json()
    assert len(dev_board["received"]) == 2 and dev_board["counts"]["aberto"] == 2
    assert master.get("/api/tickets?sector=cobranca", headers=HOST).status_code == 200


def test_master_opens_ticket_on_behalf_of_sector(tmp_path):
    world = World(tmp_path)
    world.add("cobranca@forge.test", "cobranca", job_role="gerente")
    master, mcsrf = world.login(MASTER)
    jur, jcsrf = world.login("cobranca@forge.test")
    base = {"title": "Algo parou", "description": "detalhe", "item": "Outro"}

    board = master.get("/api/tickets?sector=financeiro", headers=HOST).json()
    assert board["can_open"] is True
    assert [t["id"] for t in board["options"]["targets"]] == ["ti", "desenvolvimento"]
    ti_board = master.get("/api/tickets?sector=ti", headers=HOST).json()
    assert [t["id"] for t in ti_board["options"]["targets"]] == ["desenvolvimento", "financeiro", "cobranca"]

    # Vale a regra do setor de origem, não a do master.
    sent = _post(master, mcsrf, "/api/tickets", {**base, "origin": "financeiro", "target": "desenvolvimento", "system": "feb"})
    assert sent.status_code == 200 and sent.json()["origin_sector"] == "financeiro"
    assert _post(master, mcsrf, "/api/tickets", {**base, "origin": "ti", "target": "ti"}).status_code == 400
    assert _post(master, mcsrf, "/api/tickets", {**base, "origin": "nao-existe", "target": "ti"}).status_code == 403
    # Usuário de setor não abre em nome de outro setor.
    assert _post(jur, jcsrf, "/api/tickets", {**base, "origin": "financeiro", "target": "ti"}).status_code == 403
    own = _post(jur, jcsrf, "/api/tickets", {**base, "origin": "cobranca", "target": "ti"})
    assert own.status_code == 200 and own.json()["origin_sector"] == "cobranca"
    assert jur.get("/api/tickets", headers=HOST).json()["can_open"] is True


def test_only_target_sector_changes_status(tmp_path):
    world = World(tmp_path)
    world.add("ti@forge.test", "ti")
    world.add("cobranca@forge.test", "cobranca", job_role="gerente")
    ti, tcsrf = world.login("ti@forge.test")
    jur, jcsrf = world.login("cobranca@forge.test")
    ticket = _post(jur, jcsrf, "/api/tickets", {"title": "Impressora", "target": "ti"}).json()
    url = f"/api/tickets/{ticket['id']}/status"
    assert _post(jur, jcsrf, url, {"status": "resolvido"}).status_code == 403
    assert _post(ti, tcsrf, url, {"status": "inventado"}).status_code == 400
    done = _post(ti, tcsrf, url, {"status": "nao_era_problema"})
    assert done.status_code == 200 and done.json()["status"] == "nao_era_problema"
    assert _post(ti, tcsrf, "/api/tickets/999/status", {"status": "resolvido"}).status_code == 404
    # Chamado do TI nunca vira issue.
    master, mcsrf = world.login(MASTER)
    not_dev = _post(master, mcsrf, f"/api/tickets/{ticket['id']}/issue")
    assert not_dev.status_code == 400 and not_dev.json()["error"] == "not_development"
    assert world.gh.created == []


def test_issue_is_created_only_by_dev_click_in_the_system_repo(tmp_path):
    world = World(tmp_path)
    world.add("cobranca@forge.test", "cobranca", job_role="gerente")
    jur, jcsrf = world.login("cobranca@forge.test")
    ticket = _post(jur, jcsrf, "/api/tickets", {
        "title": "Boleto não gera", "description": "Erro ao emitir.", "target": "desenvolvimento",
        "system": "cob", "item": "Outro",
    }).json()
    assert world.gh.created == [], "abrir chamado não escreve no GitHub"
    url = f"/api/tickets/{ticket['id']}/issue"
    assert _post(jur, jcsrf, url).status_code == 403
    assert world.gh.created == []
    master, mcsrf = world.login(MASTER)
    res = _post(master, mcsrf, url)
    assert res.status_code == 200, res.text
    data = res.json()
    assert world.gh.created == [("ferreiraeborzone/sistema-cobranca-monolith", "Boleto não gera")]
    assert data["issue_repo"] == "ferreiraeborzone/sistema-cobranca-monolith"
    assert data["issue_url"].endswith("/issues/77") and data["status"] == "em_andamento" and data["board"] == "ok"
    assert world.gh.added == [data["issue_url"]]
    assert "cobranca@forge.test" not in world.gh.bodies[0] and "Erro ao emitir." in world.gh.bodies[0]
    again = _post(master, mcsrf, url)
    assert again.status_code == 409 and len(world.gh.created) == 1
    actions = [row[0] for row in world.repo.fetch("SELECT action FROM audit_log WHERE action LIKE 'ticket.%'")]
    assert {"ticket.create", "ticket.issue"} <= set(actions)


def test_ti_asks_dev_to_change_the_forge(tmp_path):
    world = World(tmp_path)
    world.add("ti@forge.test", "ti")
    ti, tcsrf = world.login("ti@forge.test")
    ticket = _post(ti, tcsrf, "/api/tickets", {
        "title": "Aba de inventário no Forge", "target": "desenvolvimento", "system": "forge",
    })
    assert ticket.status_code == 200 and ticket.json()["system_label"] == "Forge"
    assert world.gh.created == []
    master, mcsrf = world.login(MASTER)
    data = _post(master, mcsrf, f"/api/tickets/{ticket.json()['id']}/issue").json()
    assert world.gh.created == [("danielxdrj/forge", "Aba de inventário no Forge")]
    assert data["issue_repo"] == "danielxdrj/forge"


def test_issue_survives_backlog_failure(tmp_path):
    world = World(tmp_path, gh=FakeGh(board_error="gh_not_logged"))
    world.add("ti@forge.test", "ti")
    ti, tcsrf = world.login("ti@forge.test")
    ticket = _post(ti, tcsrf, "/api/tickets", {
        "title": "Tela travada", "target": "desenvolvimento", "system": "feb",
    }).json()
    master, mcsrf = world.login(MASTER)
    data = _post(master, mcsrf, f"/api/tickets/{ticket['id']}/issue").json()
    assert data["board"] == "gh_not_logged" and data["issue_url"]


def test_ticket_text_is_redacted(tmp_path):
    world = World(tmp_path)
    world.add("ti@forge.test", "ti")
    ti, tcsrf = world.login("ti@forge.test")
    secret = "ghp_" + "a1B2" * 9
    ticket = _post(ti, tcsrf, "/api/tickets", {
        "title": "Token exposto", "description": f"o token é {secret}", "target": "desenvolvimento", "system": "feb",
    }).json()
    assert secret not in ticket["description"]


def test_cli_creates_first_master_without_echoing_password(tmp_path):
    settings = _settings(tmp_path)
    env = {"FORGE_CONFIG_DIR": str(tmp_path), "FORGE_DATABASE_URL": settings.database_url}
    password = _pw()
    out, err = io.StringIO(), io.StringIO()
    code = auth_run(
        ["user-create", "--email", "dev@forge.test", "--name", "Dev", "--sector", "desenvolvimento",
         "--level", "master"],
        env, out=out, err=err, read_password=lambda _prompt: password,
    )
    assert code == 0, err.getvalue()
    assert password not in out.getvalue() + err.getvalue()
    repo = open_repository(settings.database_url)
    accounts = LocalAccounts(repo, AuthStore(repo))
    principal, _token = accounts.authenticate("dev@forge.test", password)
    assert accounts.level_of(principal.identity_id) == "master"
    mismatch = iter([_pw(), _pw()])
    code = auth_run(
        ["user-create", "--email", "outro@forge.test", "--sector", "ti", "--level", "usuario"],
        env, out=io.StringIO(), err=io.StringIO(), read_password=lambda _prompt: next(mismatch),
    )
    assert code == 1


def test_cobranca_opens_only_with_manager_and_juridico_is_out(tmp_path):
    world = World(tmp_path)
    ident = world.add("colab@forge.test", "cobranca")
    world.add("sub@forge.test", "cobranca", job_role="subgerente")
    colab, ccsrf = world.login("colab@forge.test")
    sub, scsrf = world.login("sub@forge.test")
    base = {"title": "Acordo não baixa", "target": "ti"}
    denied = _post(colab, ccsrf, "/api/tickets", base)
    assert denied.status_code == 403 and denied.json()["error"] == "lead_only"
    board = colab.get("/api/tickets", headers=HOST).json()
    assert board["can_open"] is False and board["lead_only"] is True
    sent = _post(sub, scsrf, "/api/tickets", base)
    assert sent.status_code == 200
    # Colega do setor vê o chamado que a gerência abriu.
    assert [t["id"] for t in colab.get("/api/tickets", headers=HOST).json()["sent"]] == [sent.json()["id"]]
    master, mcsrf = world.login(MASTER)
    promoted = _post(master, mcsrf, f"/api/users/{ident}/state", {"job_role": "gerente"})
    assert promoted.status_code == 200 and promoted.json()["job_role"] == "gerente"
    colab, ccsrf = world.login("colab@forge.test")
    assert _post(colab, ccsrf, "/api/tickets", base).status_code == 200
    # Jurídico fora de uso: sem conta nova, fora dos destinos e da orquestração.
    novo = _post(master, mcsrf, "/api/users", {"email": "j@forge.test", "sector": "juridico", "password": _pw()})
    assert novo.status_code == 400 and novo.json()["error"] == "inactive_sector"
    targets = [t["id"] for t in master.get("/api/tickets?sector=ti", headers=HOST).json()["options"]["targets"]]
    assert "juridico" not in targets and "cobranca" in targets
    overview = master.get("/api/sectors/access", headers=HOST).json()
    assert "juridico" not in [s["id"] for s in overview["sectors"]]


# --- Níveis master -> admin -> usuário e áreas por pessoa (18/12/2026) -------------------------

JUNIOR_TABS = ["chamados", "email", "tarefas", "investigacao"]


def _users(client, sector=""):
    res = client.get("/api/users" + (f"?sector={sector}" if sector else ""), headers=HOST)
    assert res.status_code == 200, res.text
    return {u["email"]: u for u in res.json()["users"]}, res.json()["scope"]


def test_dev_junior_uses_only_her_tabs(tmp_path):
    world = World(tmp_path)
    ident = world.add("junior@forge.test", "desenvolvimento")
    master, csrf = world.login(MASTER)
    saved = _post(master, csrf, f"/api/users/{ident}/tabs", {"tabs": ["tarefas", "investigacao", "email", "chamados"]})
    assert saved.status_code == 200, saved.text
    assert saved.json()["tabs"] == ["tarefas", "investigacao", "chamados", "email"]  # ordem do catálogo
    assert saved.json()["custom_tabs"] is True
    junior, jcsrf = world.login("junior@forge.test")
    who = junior.get("/api/auth/whoami", headers=HOST).json()
    assert who["level"] == "usuario" and who["developer"] is False and who["manages_users"] is False
    assert sorted(who["tabs"]) == sorted(JUNIOR_TABS)
    for url in ("/api/tasks", "/api/repos", "/api/investigations", "/api/connections", "/api/tickets"):
        assert junior.get(url, headers=HOST).status_code == 200, url
    for url in ("/api/graphs", "/api/context-graph", "/api/agents", "/api/radar", "/api/users", "/api/sectors/access"):
        assert junior.get(url, headers=HOST).status_code == 403, url
    # Ganhou a Teia: vale no próximo pedido, sem sair.
    more = _post(master, csrf, f"/api/users/{ident}/tabs", {"tabs": [*JUNIOR_TABS, "teia"]})
    assert more.status_code == 200, more.text
    assert junior.get("/api/graphs", headers=HOST).status_code == 200
    # Fila de chamados do Desenvolvimento também é dela.
    ti = world.add("ti@forge.test", "ti")
    tclient, tcsrf = world.login("ti@forge.test")
    sent = _post(tclient, tcsrf, "/api/tickets", {"title": "Forge lento", "target": "desenvolvimento", "system": "forge"})
    assert sent.status_code == 200, sent.text
    moved = _post(junior, jcsrf, f"/api/tickets/{sent.json()['id']}/status", {"status": "em_andamento"})
    assert moved.status_code == 200, moved.text
    assert ti


def test_sector_admin_creates_only_usuarios_of_own_sector(tmp_path):
    world = World(tmp_path)
    world.add("chefe.ti@forge.test", "ti", level="admin")
    world.add("cob@forge.test", "cobranca")
    admin, csrf = world.login("chefe.ti@forge.test")
    who = admin.get("/api/auth/whoami", headers=HOST).json()
    assert who["level"] == "admin" and who["manages_users"] is True and who["developer"] is False
    made = _post(admin, csrf, "/api/users", {"email": "novo.ti@forge.test", "sector": "ti", "password": _pw()})
    assert made.status_code == 200, made.text
    for payload in (
        {"email": "x@forge.test", "sector": "cobranca", "password": _pw()},
        {"email": "y@forge.test", "sector": "ti", "level": "admin", "password": _pw()},
        {"email": "z@forge.test", "sector": "desenvolvimento", "level": "master", "password": _pw()},
    ):
        assert _post(admin, csrf, "/api/users", payload).status_code == 403, payload
    users, scope = _users(admin)
    assert set(users) == {"chefe.ti@forge.test", "novo.ti@forge.test"}
    assert scope["sectors"] == ["ti"] and scope["levels"] == ["usuario"] and scope["tab_ceiling"] == ["chamados"]
    assert users["chefe.ti@forge.test"]["can_edit"] is False and users["novo.ti@forge.test"]["can_edit"] is True
    assert admin.get("/api/users?sector=cobranca", headers=HOST).status_code == 403
    novo = made.json()["id"]
    # Não promove nem mexe em outro setor.
    assert _post(admin, csrf, f"/api/users/{novo}/level", {"level": "admin"}).status_code == 403
    assert _post(admin, csrf, f"/api/users/{novo}/state", {"sector": "cobranca"}).status_code == 403
    # Só libera para os outros as abas que ele mesmo tem.
    beyond = _post(admin, csrf, f"/api/users/{novo}/tabs", {"tabs": ["chamados", "agentes"]})
    assert beyond.status_code == 403 and beyond.json()["error"] == "tabs_beyond_own"
    master, mcsrf = world.login(MASTER)
    chefe = _users(master)[0]["chefe.ti@forge.test"]["id"]
    assert _post(master, mcsrf, f"/api/users/{chefe}/tabs", {"tabs": ["chamados", "agentes"]}).status_code == 200
    assert _post(admin, csrf, f"/api/users/{novo}/tabs", {"tabs": ["chamados", "agentes"]}).status_code == 200
    assert _post(admin, csrf, f"/api/users/{novo}/password", {"password": _pw()}).status_code == 200
    # Admin de setor não mexe em ninguém de fora nem no master.
    cob = _users(master)[0]["cob@forge.test"]["id"]
    me = master.get("/api/auth/whoami", headers=HOST).json()["identity"]
    for target in (cob, me):
        assert _post(admin, csrf, f"/api/users/{target}/password", {"password": _pw()}).status_code == 403
        assert _post(admin, csrf, f"/api/users/{target}/remove").status_code == 403


def test_dev_admin_works_as_dev_and_creates_admins_but_not_master(tmp_path):
    world = World(tmp_path)
    world.add("lider@forge.test", "desenvolvimento", level="admin")
    admin, csrf = world.login("lider@forge.test")
    who = admin.get("/api/auth/whoami", headers=HOST).json()
    assert who["developer"] is True and who["manages_users"] is True and "editor" in who["roles"]
    for url in ("/api/tasks", "/api/graphs", "/api/agents", "/api/tickets?sector=desenvolvimento"):
        assert admin.get(url, headers=HOST).status_code == 200, url
    _users_now, scope = _users(admin)
    assert scope["levels"] == ["admin", "usuario"] and "cobranca" in scope["sectors"]
    cob_admin = _post(admin, csrf, "/api/users", {
        "email": "chefe.cob@forge.test", "sector": "cobranca", "level": "admin", "password": _pw(),
    })
    assert cob_admin.status_code == 200, cob_admin.text
    assert cob_admin.json()["level"] == "admin"
    junior = _post(admin, csrf, "/api/users", {
        "email": "jr@forge.test", "sector": "desenvolvimento", "password": _pw(), "tabs": JUNIOR_TABS,
    })
    assert junior.status_code == 200, junior.text
    assert sorted(junior.json()["tabs"]) == sorted(JUNIOR_TABS)
    master_try = _post(admin, csrf, "/api/users", {
        "email": "m@forge.test", "sector": "desenvolvimento", "level": "master", "password": _pw(),
    })
    assert master_try.status_code == 403
    assert _post(admin, csrf, f"/api/users/{junior.json()['id']}/level", {"level": "master"}).status_code == 403
    master_id = _users(admin)[0][MASTER]["id"]
    assert _users(admin)[0][MASTER]["can_edit"] is False
    assert _post(admin, csrf, f"/api/users/{master_id}/password", {"password": _pw()}).status_code == 403
    assert _post(admin, csrf, f"/api/users/{master_id}/level", {"level": "usuario"}).status_code == 403
    # Conexões e configurações globais seguem só do master.
    assert admin.get("/api/sectors/access", headers=HOST).status_code == 403


def test_edit_user_after_creation_and_remove(tmp_path):
    world = World(tmp_path)
    ident = world.add("pessoa@forge.test", "ti")
    master, csrf = world.login(MASTER)
    assert _post(master, csrf, f"/api/users/{ident}/tabs", {"tabs": ["chamados", "agentes"]}).status_code == 200
    bad = _post(master, csrf, f"/api/users/{ident}/tabs", {"tabs": ["tarefas"]})
    assert bad.status_code == 400 and bad.json()["error"] == "invalid_tabs"
    # Trocar de setor volta as abas para o padrão do setor novo.
    moved = _post(master, csrf, f"/api/users/{ident}/state", {"sector": "cobranca"})
    assert moved.status_code == 200 and moved.json()["sector"] == "cobranca"
    assert moved.json()["tabs"] == ["chamados"] and moved.json()["custom_tabs"] is False
    up = _post(master, csrf, f"/api/users/{ident}/level", {"level": "admin"})
    assert up.status_code == 200 and up.json()["level"] == "admin"
    person, _ = world.login("pessoa@forge.test")
    assert person.get("/api/auth/whoami", headers=HOST).json()["manages_users"] is True
    # Indo para Desenvolvimento como usuário, ganha o papel editor; voltando, perde.
    down = _post(master, csrf, f"/api/users/{ident}/level", {"level": "usuario"})
    assert down.status_code == 200
    assert person.get("/api/auth/whoami", headers=HOST).status_code == 401  # rebaixar derruba a sessão
    to_dev = _post(master, csrf, f"/api/users/{ident}/state", {"sector": "desenvolvimento"})
    assert to_dev.status_code == 200
    assert world.accounts._store.has_role(ident, "editor")
    back = _post(master, csrf, f"/api/users/{ident}/state", {"sector": "ti"})
    assert back.status_code == 200 and not world.accounts._store.has_role(ident, "editor")
    # Excluir: some da lista, não entra mais e o e-mail continua reservado.
    me = master.get("/api/auth/whoami", headers=HOST).json()["identity"]
    assert _post(master, csrf, f"/api/users/{me}/remove").status_code == 409
    assert _post(master, csrf, f"/api/users/{ident}/remove").status_code == 200
    assert "pessoa@forge.test" not in _users(master)[0]
    assert world.try_login("pessoa@forge.test", world.passwords["pessoa@forge.test"])[1].status_code == 401
    assert _post(master, csrf, f"/api/users/{ident}/remove").status_code == 404
    again = _post(master, csrf, "/api/users", {"email": "pessoa@forge.test", "sector": "ti", "password": _pw()})
    assert again.status_code == 409


def test_legacy_editor_without_level_stays_full_developer(tmp_path):
    world = World(tmp_path)
    ident = world.add("antigo@forge.test", "desenvolvimento")
    # Conta anterior à migration 0028: papel editor e nível vazio.
    with world.repo.transaction() as tx:
        tx.execute(
            "INSERT INTO account_states (identity_id, sector, active, set_by, set_at, job_role) "
            "VALUES (?, 'desenvolvimento', 1, 'teste', '2026-12-01T00:00:00+00:00', '')",
            (ident,),
        )
    assert world.accounts._store.has_role(ident, "editor")
    assert world.accounts.level_of(ident) == "admin"
    client, _ = world.login("antigo@forge.test")
    assert client.get("/api/auth/whoami", headers=HOST).json()["developer"] is True

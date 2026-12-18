"""Contas locais: login por e-mail e senha, setor, nível e situação (ADR-018).

Regras:
- A identidade local é `local:<uuid>`. Em `identities.github_id` vai um número negativo reservado,
  porque a coluna é NOT NULL UNIQUE e a tabela é append-only (ADR-014). Nunca colide com o GitHub.
- No banco fica só o hash scrypt da senha, com parâmetros e sal no próprio texto.
- Tudo é append-only: trocar senha é credencial nova e revogação da antiga; mudar setor ou
  desativar é linha nova em `account_states`.
- Nível: master -> admin -> usuario (18/12/2026).
  - `master` = papéis `owner` + `editor` (ADR-014), só em Desenvolvimento. Vê e altera tudo.
  - `admin` gerencia usuários. O de Desenvolvimento trabalha como dev (papel `editor`), vê todos
    os setores e cria usuário e admin em qualquer setor; o dos outros setores cria só usuário do
    próprio setor. Só o master cria master.
  - `usuario` não gerencia ninguém e vê só as abas dele. Em Desenvolvimento tem o papel `editor`
    (os serviços de Tarefas e Investigação exigem), mas a web só libera as abas da pessoa.
- Abas por pessoa: `account_states.tabs`. Sem escolha gravada, vale o padrão do setor.
- Excluir é linha nova com `removed = 1`: a conta fica inativa e sai das listas.
- A resposta de login é a mesma para e-mail inexistente, senha errada e conta desativada.
- Não existe conta padrão nem senha no código. A primeira conta master nasce pela CLI.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import NamedTuple

from ..areas.catalog import DEFAULT_TABS, SECTOR_TABS
from ..errors import AuthenticationError, AuthorizationError, ForgeError
from ..storage.sql import SqlRepository
from .store import AuthStore, Principal

SECTORS = ("desenvolvimento", "ti", "juridico", "financeiro", "cobranca")
DEV = "desenvolvimento"
# Setores fora de uso (decisão de 12/12/2026): não recebem conta nova nem mudança para eles.
INACTIVE_SECTORS = frozenset({"juridico"})
LEVELS = ("master", "admin", "usuario")
_RANK = {"usuario": 0, "admin": 1, "master": 2}
# Função da pessoa no setor. Na Cobrança, só gerente e subgerente abrem chamado.
JOB_ROLES = ("gerente", "subgerente", "colaborador")
DEFAULT_JOB_ROLE = "colaborador"
MIN_PASSWORD = 8
MAX_PASSWORD = 128
MAX_NAME = 120
MAX_EMAIL = 254
LOCK_WINDOW_SECONDS = 15 * 60
MAX_FAILURES_EMAIL = 5
MAX_FAILURES_IP = 30
_SCRYPT_N = 2 ** 15
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_MAXMEM = 128 * 1024 * 1024
_EMAIL = re.compile(r"^[a-z0-9._%+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+$")


class AccountError(ForgeError):
    """Validação de conta. Código fixo, sem dados da pessoa."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _now() -> str:
    return datetime.now(UTC).isoformat()


def normalize_email(value) -> str:
    email = str(value or "").strip().lower()
    if not email or len(email) > MAX_EMAIL or not _EMAIL.match(email):
        raise AccountError("invalid_email")
    return email


def _check_password(password, email: str = "") -> str:
    if not isinstance(password, str) or not (MIN_PASSWORD <= len(password) <= MAX_PASSWORD):
        raise AccountError("weak_password")
    if email and password.strip().lower() == email:
        raise AccountError("weak_password")
    return password


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P,
        maxmem=_SCRYPT_MAXMEM, dklen=32,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        kind, n, r, p, salt, expected = stored.split("$")
        if kind != "scrypt":
            return False
        raw_salt, raw_expected = base64.b64decode(salt), base64.b64decode(expected)
        digest = hashlib.scrypt(
            password.encode("utf-8"), salt=raw_salt, n=int(n), r=int(r), p=int(p),
            maxmem=_SCRYPT_MAXMEM, dklen=len(raw_expected),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest, raw_expected)


# Hash de comparação para e-mail inexistente: o tempo de resposta não revela se a conta existe.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def _email_key(email: str) -> str:
    return hashlib.sha256(email.encode("utf-8")).hexdigest()[:32]


class AccountState(NamedTuple):
    """Linha mais recente de `account_states`. `level` vazio = conta anterior à migration 0028."""

    sector: str
    active: bool
    job_role: str
    level: str
    tabs: tuple[str, ...] | None
    removed: bool


_STATE_COLUMNS = "sector, active, job_role, level, tabs, removed"


def may_manage(actor_level: str, actor_sector: str | None, sector: str, level: str) -> bool:
    """Quem gerencia quem: master tudo; admin de Desenvolvimento cria usuário e admin em qualquer
    setor; admin dos outros setores, só usuário do próprio setor. Ninguém além do master toca em master."""
    if actor_level == "master":
        return True
    if actor_level != "admin" or level == "master":
        return False
    if actor_sector == DEV:
        return level in ("admin", "usuario")
    return sector == actor_sector and level == "usuario"


def sector_tab_ids(sector: str) -> list[str]:
    return [tab for tab, _label in SECTOR_TABS.get(sector, ())]


def clean_tabs(sector: str, tabs) -> tuple[str, ...] | None:
    """Abas escolhidas para a pessoa, na ordem do catálogo. None = seguir o padrão do setor."""
    if tabs is None:
        return None
    if not isinstance(tabs, (list, tuple)) or not all(isinstance(t, str) for t in tabs):
        raise AccountError("invalid_tabs")
    allowed = sector_tab_ids(sector)
    if not set(tabs) <= set(allowed):
        raise AccountError("invalid_tabs")
    return tuple(tab for tab in allowed if tab in tabs)


class LocalAccounts:
    def __init__(self, repo: SqlRepository, store: AuthStore, clock=None):
        self._repo = repo
        self._store = store
        self._clock = clock or _now

    # --- leitura ---

    def _rows(self, sql: str, params: tuple, tx=None) -> list:
        return tx.execute(sql, params).fetchall() if tx is not None else self._repo.fetch(sql, params)

    def _state(self, identity_id: str, tx=None) -> AccountState | None:
        """Linha mais recente da conta. Função vazia (conta antiga) = colaborador."""
        rows = self._rows(
            f"SELECT {_STATE_COLUMNS} FROM account_states WHERE identity_id = ? ORDER BY seq DESC LIMIT 1",
            (identity_id,), tx,
        )
        if not rows:
            return None
        sector, active, job_role, level, tabs, removed = rows[0]
        return AccountState(
            sector, bool(active), job_role or DEFAULT_JOB_ROLE, level or "",
            None if tabs is None else tuple(t for t in str(tabs).split(",") if t), bool(removed),
        )

    def _has_role(self, identity_id: str, role: str, tx=None) -> bool:
        if tx is not None:
            return self._store._has_role_in_tx(tx, identity_id, role)
        return self._store.has_role(identity_id, role)

    def _level(self, identity_id: str, tx=None) -> str:
        if self._has_role(identity_id, "owner", tx):
            return "master"
        state = self._state(identity_id, tx)
        if state is not None and state.level:
            return state.level
        # Conta anterior ao nível admin: quem já tinha o papel editor trabalhava como dev completo.
        return "admin" if self._has_role(identity_id, "editor", tx) else "usuario"

    def level_of(self, identity_id: str) -> str:
        return self._level(identity_id)

    def _sector(self, identity_id: str, tx=None) -> str | None:
        state = self._state(identity_id, tx)
        if state is not None:
            return state.sector
        if self._has_role(identity_id, "owner", tx) or self._has_role(identity_id, "editor", tx):
            return DEV
        return None

    def sector_of(self, identity_id: str) -> str | None:
        """Setor da pessoa. Conta GitHub antiga com papel e sem setor gravado é de Desenvolvimento."""
        return self._sector(identity_id)

    def sector_tabs(self, sector: str, tx=None) -> tuple[str, ...]:
        """Padrão do setor: a escolha do master na orquestração ou, sem linha, `DEFAULT_TABS`."""
        rows = self._rows("SELECT tab, enabled FROM sector_area_access WHERE sector = ?", (sector,), tx)
        chosen = {row[0]: bool(row[1]) for row in rows}
        return tuple(tab for tab in sector_tab_ids(sector) if chosen.get(tab, tab in DEFAULT_TABS))

    def effective_tabs(self, identity_id: str, tx=None) -> tuple[str, ...]:
        """Abas da pessoa: as escolhidas para ela ou, sem escolha, o padrão do setor."""
        sector = self._sector(identity_id, tx)
        if sector is None:
            return ()
        state = self._state(identity_id, tx)
        if state is not None and state.tabs is not None:
            return tuple(tab for tab in sector_tab_ids(sector) if tab in state.tabs)
        return self.sector_tabs(sector, tx)

    def job_role_of(self, identity_id: str) -> str:
        state = self._state(identity_id)
        return state.job_role if state is not None else DEFAULT_JOB_ROLE

    def is_active(self, identity_id: str) -> bool:
        state = self._state(identity_id)
        return True if state is None else state.active and not state.removed

    def _credential(self, identity_id: str, tx=None) -> tuple[str, str, bool] | None:
        rows = self._rows(
            "SELECT c.id, c.password_hash, c.must_change FROM local_credentials c "
            "WHERE c.identity_id = ? AND NOT EXISTS ("
            "SELECT 1 FROM local_credential_revocations r WHERE r.credential_id = c.id) "
            "ORDER BY c.created_at DESC, c.id DESC LIMIT 1",
            (identity_id,), tx,
        )
        if not rows:
            return None
        return rows[0][0], rows[0][1], bool(rows[0][2])

    def must_change(self, identity_id: str) -> bool:
        if not identity_id.startswith("local:"):
            return False
        credential = self._credential(identity_id)
        return bool(credential and credential[2])

    def github_of(self, identity_id: str) -> dict | None:
        if identity_id.startswith("gh:"):
            rows = self._repo.fetch("SELECT github_id, login FROM identities WHERE id = ?", (identity_id,))
        else:
            rows = self._repo.fetch(
                "SELECT github_id, github_login FROM github_links WHERE identity_id = ? ORDER BY seq DESC LIMIT 1",
                (identity_id,),
            )
        if not rows:
            return None
        return {"id": rows[0][0], "login": rows[0][1]}

    def profile(self, identity_id: str) -> dict:
        rows = self._repo.fetch("SELECT email, name FROM local_accounts WHERE identity_id = ?", (identity_id,))
        state = self._state(identity_id)
        return {
            "email": rows[0][0] if rows else "",
            "name": rows[0][1] if rows else "",
            "local": bool(rows),
            "level": self.level_of(identity_id),
            "sector": self.sector_of(identity_id),
            "job_role": self.job_role_of(identity_id),
            "active": self.is_active(identity_id),
            "removed": bool(state and state.removed),
            "tabs": list(self.effective_tabs(identity_id)),
            "custom_tabs": bool(state and state.tabs is not None),
            "must_change": self.must_change(identity_id),
            "github": self.github_of(identity_id),
        }

    def _manager(self, principal: Principal, tx=None) -> tuple[str, str | None]:
        """Nível e setor de quem gerencia. Usuário, conta inativa ou sem setor não gerencia ninguém."""
        ident = principal.identity_id
        state = self._state(ident, tx)
        level = self._level(ident, tx)
        if (state is not None and (not state.active or state.removed)) or level not in ("master", "admin"):
            raise AuthorizationError("forbidden")
        return level, self._sector(ident, tx)

    def manage_scope(self, principal: Principal) -> dict:
        """O que a pessoa pode criar: setores, níveis e, para admin de setor, o teto de abas."""
        self._store.require_session(principal)
        level, sector = self._manager(principal)
        whole = level == "master" or sector == DEV
        sectors = [s for s in SECTORS if s not in INACTIVE_SECTORS] if whole else [sector]
        levels = [lv for lv in LEVELS if may_manage(level, sector, sectors[0] if not whole else DEV, lv)]
        return {
            "level": level,
            "sectors": sectors,
            "levels": levels,
            # Admin de setor só libera para outra pessoa as abas que ele mesmo tem.
            "tab_ceiling": None if whole else list(self.effective_tabs(principal.identity_id)),
            # Abas de cada setor e o padrão de cada um (para a tela marcar as áreas).
            "tabs": {
                s: [{"id": tab, "label": label} for tab, label in SECTOR_TABS.get(s, ())] for s in sectors
            },
            "defaults": {s: list(self.sector_tabs(s)) for s in sectors},
        }

    def list_users(self, principal: Principal, sector: str | None = None) -> list[dict]:
        """Contas que a pessoa gerencia. Admin de setor vê só o próprio setor; excluídas não aparecem."""
        self._store.require_session(principal)
        level, own = self._manager(principal)
        if level != "master" and own != DEV:
            if sector and sector != own:
                raise AuthorizationError("forbidden")
            sector = own
        rows = self._repo.fetch("SELECT id, login, created_at FROM identities ORDER BY created_at, id")
        users = []
        for identity_id, login, created_at in rows:
            view = self.profile(identity_id)
            if view["removed"] or (not view["local"] and view["sector"] is None):
                continue  # excluída, ou conta GitHub que entrou e nunca recebeu papel nem setor
            if sector and view["sector"] != sector:
                continue
            view.update({
                "id": identity_id, "login": login, "created_at": created_at,
                "can_edit": may_manage(level, own, view["sector"], view["level"]),
            })
            users.append(view)
        return users

    # --- login ---

    def _locked(self, email_key: str, ip: str) -> bool:
        since = (datetime.fromisoformat(self._clock()) - timedelta(seconds=LOCK_WINDOW_SECONDS)).isoformat()
        last_ok = self._repo.fetch(
            "SELECT MAX(at) FROM login_attempts WHERE email_key = ? AND ok = 1 AND at > ?", (email_key, since),
        )[0][0] or since
        by_email = self._repo.fetch(
            "SELECT COUNT(*) FROM login_attempts WHERE email_key = ? AND ok = 0 AND at > ?", (email_key, last_ok),
        )[0][0]
        if by_email >= MAX_FAILURES_EMAIL:
            return True
        if not ip:
            return False
        by_ip = self._repo.fetch(
            "SELECT COUNT(*) FROM login_attempts WHERE ip = ? AND ok = 0 AND at > ?", (ip, since),
        )[0][0]
        return by_ip >= MAX_FAILURES_IP

    def _attempt(self, email_key: str, ip: str, ok: bool) -> None:
        with self._repo.transaction() as tx:
            tx.execute(
                "INSERT INTO login_attempts (email_key, ip, ok, at) VALUES (?, ?, ?, ?)",
                (email_key, ip[:64], 1 if ok else 0, self._clock()),
            )

    def authenticate(self, email, password, *, ip: str = "", expires_at: str | None = None) -> tuple[Principal, str]:
        """Confere e-mail e senha e abre a sessão. Falha sempre com `invalid_credentials` ou `locked`."""
        try:
            email = normalize_email(email)
        except AccountError:
            email = ""
        key = _email_key(email or "invalido")
        ip = str(ip or "")
        if self._locked(key, ip):
            self._repo.record_audit("anon:web", "auth.local_login", "web", "error: locked")
            raise AuthenticationError("locked")
        rows = self._repo.fetch("SELECT identity_id FROM local_accounts WHERE email = ?", (email,)) if email else []
        identity_id = rows[0][0] if rows else None
        credential = self._credential(identity_id) if identity_id else None
        supplied = password if isinstance(password, str) and len(password) <= MAX_PASSWORD else ""
        good = verify_password(supplied, credential[1] if credential else _DUMMY_HASH)
        if not (identity_id and credential and good and self.is_active(identity_id)):
            self._attempt(key, ip, False)
            self._repo.record_audit("anon:web", "auth.local_login", "web", "error: invalid_credentials")
            raise AuthenticationError("invalid_credentials")

        def _still_valid(tx) -> None:
            state = self._state(identity_id, tx)
            current = self._credential(identity_id, tx)
            if (state is not None and not state[1]) or current is None or current[0] != credential[0]:
                raise AuthenticationError("invalid_credentials")

        principal, token = self._store.open_identity_session(
            identity_id, email, expires_at=expires_at, tx_check=_still_valid,
        )
        self._attempt(key, ip, True)
        return principal, token

    # --- escrita ---

    def _write_state(self, tx, identity_id: str, actor: str, *, sector: str, active: bool, job_role: str,
                     level: str, tabs: tuple[str, ...] | None, removed: bool = False) -> None:
        tx.execute(
            "INSERT INTO account_states (identity_id, sector, active, set_by, set_at, job_role, level, tabs, removed) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (identity_id, sector, 1 if active else 0, actor, self._clock(), job_role,
             "" if level == "master" else level, None if tabs is None else ",".join(tabs), 1 if removed else 0),
        )

    def _current(self, tx, identity_id: str) -> AccountState:
        """Estado atual, com o padrão para conta GitHub antiga que nunca teve linha gravada."""
        state = self._state(identity_id, tx)
        if state is None:
            return AccountState(self._sector(identity_id, tx) or DEV, True, DEFAULT_JOB_ROLE, "", None, False)
        return state

    def _grant(self, tx, identity_id: str, role: str, actor: str) -> None:
        if not self._store._has_role_in_tx(tx, identity_id, role):
            tx.execute(
                "INSERT INTO role_grants (identity_id, role, granted_by, granted_at) VALUES (?, ?, ?, ?)",
                (identity_id, role, actor, self._clock()),
            )

    def _revoke(self, tx, identity_id: str, roles: tuple[str, ...], actor: str) -> None:
        marks = ", ".join("?" for _ in roles)
        grants = tx.execute(
            f"SELECT g.id FROM role_grants g WHERE g.identity_id = ? AND g.role IN ({marks}) "
            "AND NOT EXISTS (SELECT 1 FROM role_revocations v WHERE v.grant_id = g.id)",
            (identity_id, *roles),
        ).fetchall()
        for (grant_id,) in grants:
            tx.execute(
                "INSERT INTO role_revocations (grant_id, revoked_by, revoked_at) VALUES (?, ?, ?)",
                (grant_id, actor, self._clock()),
            )

    def _sync_roles(self, tx, identity_id: str, sector: str, level: str, actor: str) -> None:
        """Papéis por baixo do nível: master = owner + editor; quem é de Desenvolvimento tem editor."""
        if level == "master":
            self._grant(tx, identity_id, "owner", actor)
            self._grant(tx, identity_id, "editor", actor)
            return
        self._revoke(tx, identity_id, ("owner",), actor)
        if sector == DEV:
            self._grant(tx, identity_id, "editor", actor)
        else:
            self._revoke(tx, identity_id, ("editor",), actor)

    def _guard(self, tx, principal: Principal, sector: str, level: str) -> tuple[str, str | None]:
        actor_level, actor_sector = self._manager(principal, tx)
        if not may_manage(actor_level, actor_sector, sector, level):
            raise AuthorizationError("forbidden")
        return actor_level, actor_sector

    def _ceiling(self, tx, principal: Principal, actor_level: str, actor_sector: str | None,
                 tabs: tuple[str, ...] | None) -> None:
        """Admin de setor não libera para outra pessoa uma aba que ele mesmo não tem."""
        if tabs is None or actor_level == "master" or actor_sector == DEV:
            return
        if not set(tabs) <= set(self.effective_tabs(principal.identity_id, tx)):
            raise AccountError("tabs_beyond_own")

    def _target(self, tx, identity_id: str) -> tuple[AccountState, str]:
        self._require_identity(tx, identity_id)
        state = self._current(tx, identity_id)
        if state.removed:
            raise AccountError("not_found")
        return state, self._level(identity_id, tx)

    def _insert_account(self, tx, actor: str, email: str, name: str, sector: str, level: str,
                        job_role: str, password: str, must_change: bool, tabs: tuple[str, ...] | None = None) -> str:
        identity_id = f"local:{uuid.uuid4().hex}"
        ts = self._clock()
        tx.execute(
            "INSERT INTO identities (id, github_id, login, created_at) VALUES (?, ?, ?, ?)",
            (identity_id, -(secrets.randbelow(2 ** 62) + 1), email, ts),
        )
        tx.execute(
            "INSERT INTO local_accounts (identity_id, email, name, created_by, created_at) VALUES (?, ?, ?, ?, ?)",
            (identity_id, email, name, actor, ts),
        )
        tx.execute(
            "INSERT INTO local_credentials (id, identity_id, password_hash, must_change, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (uuid.uuid4().hex, identity_id, hash_password(password), 1 if must_change else 0, actor, ts),
        )
        self._write_state(tx, identity_id, actor, sector=sector, active=True, job_role=job_role, level=level, tabs=tabs)
        self._sync_roles(tx, identity_id, sector, level, actor)
        tx.audit(actor, "account.create", f"identity:{identity_id}", f"ok: sector={sector} level={level} job_role={job_role}")
        return identity_id

    @staticmethod
    def _validated(email, name, sector, level, job_role, password) -> tuple[str, str, str, str, str, str]:
        email = normalize_email(email)
        name = str(name or "").strip()
        if len(name) > MAX_NAME:
            raise AccountError("invalid_name")
        if sector not in SECTORS:
            raise AccountError("invalid_sector")
        if sector in INACTIVE_SECTORS:
            raise AccountError("inactive_sector")
        job_role = job_role or DEFAULT_JOB_ROLE
        if job_role not in JOB_ROLES:
            raise AccountError("invalid_job_role")
        if level not in LEVELS:
            raise AccountError("invalid_level")
        if level == "master" and sector != "desenvolvimento":
            raise AccountError("master_only_development")
        return email, name, sector, level, job_role, _check_password(password, email)

    def _create(self, tx, actor: str, values: tuple, must_change: bool, tabs=None) -> str:
        if tx.execute("SELECT 1 FROM local_accounts WHERE email = ?", (values[0],)).fetchall():
            raise AccountError("email_taken")
        return self._insert_account(tx, actor, *values, must_change, tabs)

    def create_account(self, principal: Principal, *, email, name="", sector, level="usuario",
                       job_role=DEFAULT_JOB_ROLE, password, tabs=None) -> dict:
        """Conta nova pelo master ou por um admin (ver `may_manage`). A senha é provisória."""
        values = self._validated(email, name, sector, level, job_role, password)
        tabs = clean_tabs(values[2], tabs)
        with self._store.authorized(principal, None) as tx:
            actor_level, actor_sector = self._guard(tx, principal, values[2], values[3])
            self._ceiling(tx, principal, actor_level, actor_sector, tabs)
            identity_id = self._create(tx, principal.identity_id, values, must_change=True, tabs=tabs)
        return {"id": identity_id, **self.profile(identity_id)}

    def create_from_cli(self, *, email, name="", sector="desenvolvimento", level="master",
                        job_role=DEFAULT_JOB_ROLE, password) -> str:
        """Só a CLI local chama: quem tem o terminal do container já controla a instalação (ADR-014)."""
        values = self._validated(email, name, sector, level, job_role, password)
        with self._repo.transaction() as tx:
            self._store.serialize_authorization(tx)
            return self._create(tx, "cli", values, must_change=False)

    def _new_credential(self, tx, identity_id: str, actor: str, password: str, must_change: bool) -> None:
        ts = self._clock()
        current = self._credential(identity_id, tx)
        if current is not None:
            tx.execute(
                "INSERT INTO local_credential_revocations (credential_id, revoked_by, revoked_at) VALUES (?, ?, ?)",
                (current[0], actor, ts),
            )
        tx.execute(
            "INSERT INTO local_credentials (id, identity_id, password_hash, must_change, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (uuid.uuid4().hex, identity_id, hash_password(password), 1 if must_change else 0, actor, ts),
        )

    def _email_of(self, identity_id: str) -> str:
        rows = self._repo.fetch("SELECT email FROM local_accounts WHERE identity_id = ?", (identity_id,))
        if not rows:
            raise AccountError("not_local")
        return rows[0][0]

    def change_password(self, principal: Principal, current, new) -> None:
        """A própria pessoa troca a senha. As outras sessões dela caem; a atual continua."""
        email = self._email_of(principal.identity_id)
        new = _check_password(new, email)
        with self._store.authorized(principal, None) as tx:
            credential = self._credential(principal.identity_id, tx)
            supplied = current if isinstance(current, str) and len(current) <= MAX_PASSWORD else ""
            if credential is None or not verify_password(supplied, credential[1]):
                raise AccountError("wrong_password")
            if verify_password(new, credential[1]):
                raise AccountError("same_password")
            self._new_credential(tx, principal.identity_id, principal.identity_id, new, must_change=False)
            rows = tx.execute(
                "SELECT s.id FROM sessions s WHERE s.identity_id = ? AND s.id <> ? "
                "AND NOT EXISTS (SELECT 1 FROM session_revocations r WHERE r.session_id = s.id)",
                (principal.identity_id, principal.session_id),
            ).fetchall()
            for (sid,) in rows:
                tx.execute(
                    "INSERT INTO session_revocations (session_id, revoked_at) VALUES (?, ?)", (sid, self._clock()),
                )
            tx.audit(principal.identity_id, "account.password_change", f"identity:{principal.identity_id}", "ok")

    def reset_password(self, principal: Principal, identity_id: str, new) -> None:
        """Quem gerencia a conta define uma senha provisória. Todas as sessões da pessoa caem."""
        email = self._email_of(identity_id)
        new = _check_password(new, email)
        with self._store.authorized(principal, None) as tx:
            state, level = self._target(tx, identity_id)
            self._guard(tx, principal, state.sector, level)
            self._new_credential(tx, identity_id, principal.identity_id, new, must_change=True)
            self._store._revoke_identity_sessions_in_tx(tx, identity_id, principal.identity_id)
            tx.audit(principal.identity_id, "account.password_reset", f"identity:{identity_id}", "ok")

    @staticmethod
    def _require_identity(tx, identity_id: str) -> None:
        if not tx.execute("SELECT 1 FROM identities WHERE id = ?", (identity_id,)).fetchall():
            raise AccountError("not_found")

    def set_state(self, principal: Principal, identity_id: str, *, sector: str | None = None,
                  active: bool | None = None, job_role: str | None = None) -> dict:
        """Muda setor, situação e/ou função. Desativar derruba as sessões. O último master não pode sair.

        Trocar de setor volta as abas da pessoa para o padrão do setor novo.
        """
        if sector is not None and sector not in SECTORS:
            raise AccountError("invalid_sector")
        if job_role is not None and job_role not in JOB_ROLES:
            raise AccountError("invalid_job_role")
        actor = principal.identity_id
        with self._store.authorized(principal, None) as tx:
            state, level = self._target(tx, identity_id)
            self._guard(tx, principal, state.sector, level)
            new_sector = sector or state.sector
            new_role = job_role or state.job_role
            if new_sector != state.sector:
                if identity_id == actor:
                    raise AccountError("cannot_change_self")
                if new_sector in INACTIVE_SECTORS:
                    raise AccountError("inactive_sector")
                if level == "master":
                    raise AccountError("master_only_development")
                self._guard(tx, principal, new_sector, level)
            new_active = state.active if active is None else bool(active)
            if not new_active:
                if identity_id == actor:
                    raise AccountError("cannot_change_self")
                if level == "master" and self._store._active_owner_count(tx) <= 1:
                    raise AccountError("last_master")
            moved = new_sector != state.sector
            self._write_state(
                tx, identity_id, actor, sector=new_sector, active=new_active, job_role=new_role,
                level=level, tabs=None if moved else state.tabs,
            )
            if moved:
                self._sync_roles(tx, identity_id, new_sector, level, actor)
            # Setor e função mudam o que a pessoa pode fazer: a sessão aberta cai.
            if not new_active or moved or new_role != state.job_role:
                self._store._revoke_identity_sessions_in_tx(tx, identity_id, actor)
            tx.audit(
                actor, "account.state", f"identity:{identity_id}",
                f"ok: sector={new_sector} active={new_active} job_role={new_role}",
            )
        return {"id": identity_id, **self.profile(identity_id)}

    def set_level(self, principal: Principal, identity_id: str, level: str) -> dict:
        """Muda o nível (master, admin ou usuário). Rebaixar derruba as sessões da pessoa."""
        if level not in LEVELS:
            raise AccountError("invalid_level")
        actor = principal.identity_id
        with self._store.authorized(principal, None) as tx:
            state, old = self._target(tx, identity_id)
            self._guard(tx, principal, state.sector, old)
            self._guard(tx, principal, state.sector, level)
            if level != old:
                if identity_id == actor:
                    raise AccountError("cannot_change_self")
                if level == "master" and state.sector != DEV:
                    raise AccountError("master_only_development")
                if old == "master" and self._store._active_owner_count(tx) <= 1:
                    raise AccountError("last_master")
                self._write_state(
                    tx, identity_id, actor, sector=state.sector, active=state.active,
                    job_role=state.job_role, level=level, tabs=state.tabs,
                )
                self._sync_roles(tx, identity_id, state.sector, level, actor)
                if _RANK[level] < _RANK[old]:
                    self._store._revoke_identity_sessions_in_tx(tx, identity_id, actor)
                tx.audit(actor, "account.level", f"identity:{identity_id}", f"ok: level={level}")
        return {"id": identity_id, **self.profile(identity_id)}

    def set_tabs(self, principal: Principal, identity_id: str, tabs) -> dict:
        """Abas liberadas para a pessoa. `None` volta ao padrão do setor. Vale no próximo clique."""
        actor = principal.identity_id
        with self._store.authorized(principal, None) as tx:
            state, level = self._target(tx, identity_id)
            actor_level, actor_sector = self._guard(tx, principal, state.sector, level)
            chosen = clean_tabs(state.sector, tabs)
            self._ceiling(tx, principal, actor_level, actor_sector, chosen)
            self._write_state(
                tx, identity_id, actor, sector=state.sector, active=state.active,
                job_role=state.job_role, level=level, tabs=chosen,
            )
            # Conta de Desenvolvimento criada antes do nível admin pode estar sem o papel editor.
            self._sync_roles(tx, identity_id, state.sector, level, actor)
            tx.audit(
                actor, "account.tabs", f"identity:{identity_id}",
                "ok: tabs=" + ("padrao" if chosen is None else ",".join(chosen) or "nenhuma"),
            )
        return {"id": identity_id, **self.profile(identity_id)}

    def remove(self, principal: Principal, identity_id: str) -> None:
        """Exclui a conta: fica inativa, perde os papéis, sai das listas e não entra mais.

        Nada é apagado (append-only): o e-mail continua reservado e o histórico fica no banco.
        """
        actor = principal.identity_id
        with self._store.authorized(principal, None) as tx:
            state, level = self._target(tx, identity_id)
            self._guard(tx, principal, state.sector, level)
            if identity_id == actor:
                raise AccountError("cannot_change_self")
            if level == "master" and self._store._active_owner_count(tx) <= 1:
                raise AccountError("last_master")
            self._write_state(
                tx, identity_id, actor, sector=state.sector, active=False, job_role=state.job_role,
                level=level, tabs=state.tabs, removed=True,
            )
            self._revoke(tx, identity_id, ("owner", "editor"), actor)
            self._store._revoke_identity_sessions_in_tx(tx, identity_id, actor)
            tx.audit(actor, "account.remove", f"identity:{identity_id}", "ok")

    def link_github(self, principal: Principal, github_id: int, github_login: str) -> dict:
        """Grava a conta GitHub conectada (id e login públicos). O token não é guardado."""
        login = str(github_login)[:100]
        with self._store.authorized(principal, "editor") as tx:
            tx.execute(
                "INSERT INTO github_links (identity_id, github_id, github_login, linked_at) VALUES (?, ?, ?, ?)",
                (principal.identity_id, int(github_id), login, self._clock()),
            )
            tx.audit(principal.identity_id, "account.github_link", f"identity:{principal.identity_id}", "ok")
        return {"id": int(github_id), "login": login}

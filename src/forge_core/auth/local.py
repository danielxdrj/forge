"""Contas locais: login por e-mail e senha, setor, nível e situação (ADR-018).

Regras:
- A identidade local é `local:<uuid>`. Em `identities.github_id` vai um número negativo reservado,
  porque a coluna é NOT NULL UNIQUE e a tabela é append-only (ADR-014). Nunca colide com o GitHub.
- No banco fica só o hash scrypt da senha, com parâmetros e sal no próprio texto.
- Tudo é append-only: trocar senha é credencial nova e revogação da antiga; mudar setor ou
  desativar é linha nova em `account_states`.
- Nível: `master` = papéis `owner` + `editor` (ADR-014); `usuario` = sem papel, só o setor.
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

from ..errors import AuthenticationError, ForgeError
from ..storage.sql import SqlRepository
from .store import AuthStore, Principal

SECTORS = ("desenvolvimento", "ti", "juridico", "financeiro", "cobranca")
# Setores fora de uso (decisão de 12/12/2026): não recebem conta nova nem mudança para eles.
INACTIVE_SECTORS = frozenset({"juridico"})
LEVELS = ("master", "usuario")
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


class LocalAccounts:
    def __init__(self, repo: SqlRepository, store: AuthStore, clock=None):
        self._repo = repo
        self._store = store
        self._clock = clock or _now

    # --- leitura ---

    def _rows(self, sql: str, params: tuple, tx=None) -> list:
        return tx.execute(sql, params).fetchall() if tx is not None else self._repo.fetch(sql, params)

    def _state(self, identity_id: str, tx=None) -> tuple[str, bool, str] | None:
        """Setor, situação e função da linha mais recente. Função vazia (conta antiga) = colaborador."""
        rows = self._rows(
            "SELECT sector, active, job_role FROM account_states WHERE identity_id = ? ORDER BY seq DESC LIMIT 1",
            (identity_id,), tx,
        )
        if not rows:
            return None
        return rows[0][0], bool(rows[0][1]), rows[0][2] or DEFAULT_JOB_ROLE

    def level_of(self, identity_id: str) -> str:
        return "master" if self._store.has_role(identity_id, "owner") else "usuario"

    def sector_of(self, identity_id: str) -> str | None:
        """Setor da pessoa. Conta GitHub antiga com papel e sem setor gravado é de Desenvolvimento."""
        state = self._state(identity_id)
        if state is not None:
            return state[0]
        if self._store.has_role(identity_id, "owner") or self._store.has_role(identity_id, "editor"):
            return "desenvolvimento"
        return None

    def job_role_of(self, identity_id: str) -> str:
        state = self._state(identity_id)
        return state[2] if state is not None else DEFAULT_JOB_ROLE

    def is_active(self, identity_id: str) -> bool:
        state = self._state(identity_id)
        return True if state is None else state[1]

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
        return {
            "email": rows[0][0] if rows else "",
            "name": rows[0][1] if rows else "",
            "local": bool(rows),
            "level": self.level_of(identity_id),
            "sector": self.sector_of(identity_id),
            "job_role": self.job_role_of(identity_id),
            "active": self.is_active(identity_id),
            "must_change": self.must_change(identity_id),
            "github": self.github_of(identity_id),
        }

    def list_users(self, owner: Principal) -> list[dict]:
        self._store.require(owner, "owner")
        rows = self._repo.fetch("SELECT id, login, created_at FROM identities ORDER BY created_at, id")
        users = []
        for identity_id, login, created_at in rows:
            view = self.profile(identity_id)
            if not view["local"] and view["sector"] is None:
                continue  # conta GitHub que entrou e nunca recebeu papel nem setor
            view.update({"id": identity_id, "login": login, "created_at": created_at})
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

    def _insert_account(self, tx, actor: str, email: str, name: str, sector: str, level: str,
                        job_role: str, password: str, must_change: bool) -> str:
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
        tx.execute(
            "INSERT INTO account_states (identity_id, sector, active, set_by, set_at, job_role) "
            "VALUES (?, ?, 1, ?, ?, ?)",
            (identity_id, sector, actor, ts, job_role),
        )
        if level == "master":
            for role in ("owner", "editor"):
                tx.execute(
                    "INSERT INTO role_grants (identity_id, role, granted_by, granted_at) VALUES (?, ?, ?, ?)",
                    (identity_id, role, actor, ts),
                )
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

    def _create(self, tx, actor: str, values: tuple, must_change: bool) -> str:
        if tx.execute("SELECT 1 FROM local_accounts WHERE email = ?", (values[0],)).fetchall():
            raise AccountError("email_taken")
        return self._insert_account(tx, actor, *values, must_change)

    def create_account(self, owner: Principal, *, email, name="", sector, level="usuario",
                       job_role=DEFAULT_JOB_ROLE, password) -> dict:
        """Conta nova pelo master. A senha é provisória: a pessoa troca no primeiro acesso."""
        values = self._validated(email, name, sector, level, job_role, password)
        with self._store.authorized(owner, "owner") as tx:
            identity_id = self._create(tx, owner.identity_id, values, must_change=True)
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

    def reset_password(self, owner: Principal, identity_id: str, new) -> None:
        """O master define uma senha provisória. Todas as sessões da pessoa caem."""
        email = self._email_of(identity_id)
        new = _check_password(new, email)
        with self._store.authorized(owner, "owner") as tx:
            self._new_credential(tx, identity_id, owner.identity_id, new, must_change=True)
            self._store._revoke_identity_sessions_in_tx(tx, identity_id, owner.identity_id)
            tx.audit(owner.identity_id, "account.password_reset", f"identity:{identity_id}", "ok")

    @staticmethod
    def _require_identity(tx, identity_id: str) -> None:
        if not tx.execute("SELECT 1 FROM identities WHERE id = ?", (identity_id,)).fetchall():
            raise AccountError("not_found")

    def set_state(self, owner: Principal, identity_id: str, *, sector: str | None = None,
                  active: bool | None = None, job_role: str | None = None) -> dict:
        """Muda setor, situação e/ou função. Desativar derruba as sessões. O último master não pode sair."""
        if sector is not None and sector not in SECTORS:
            raise AccountError("invalid_sector")
        if job_role is not None and job_role not in JOB_ROLES:
            raise AccountError("invalid_job_role")
        fallback = self.sector_of(identity_id) or "desenvolvimento"
        with self._store.authorized(owner, "owner") as tx:
            self._require_identity(tx, identity_id)
            state = self._state(identity_id, tx)
            cur_sector = state[0] if state else fallback
            cur_active = state[1] if state else True
            cur_role = state[2] if state else DEFAULT_JOB_ROLE
            new_sector = sector or cur_sector
            new_role = job_role or cur_role
            if new_sector != cur_sector and new_sector in INACTIVE_SECTORS:
                raise AccountError("inactive_sector")
            new_active = cur_active if active is None else bool(active)
            is_master = self._store._has_role_in_tx(tx, identity_id, "owner")
            if is_master and new_sector != "desenvolvimento":
                raise AccountError("master_only_development")
            if not new_active:
                if identity_id == owner.identity_id:
                    raise AccountError("cannot_change_self")
                if is_master and self._store._active_owner_count(tx) <= 1:
                    raise AccountError("last_master")
            tx.execute(
                "INSERT INTO account_states (identity_id, sector, active, set_by, set_at, job_role) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (identity_id, new_sector, 1 if new_active else 0, owner.identity_id, self._clock(), new_role),
            )
            # A função muda o que a pessoa pode fazer: a sessão aberta cai, como na troca de setor.
            if not new_active or new_sector != cur_sector or new_role != cur_role:
                self._store._revoke_identity_sessions_in_tx(tx, identity_id, owner.identity_id)
            tx.audit(
                owner.identity_id, "account.state", f"identity:{identity_id}",
                f"ok: sector={new_sector} active={new_active} job_role={new_role}",
            )
        return {"id": identity_id, **self.profile(identity_id)}

    def set_level(self, owner: Principal, identity_id: str, level: str) -> dict:
        if level not in LEVELS:
            raise AccountError("invalid_level")
        with self._store.authorized(owner, "owner") as tx:
            self._require_identity(tx, identity_id)
            ts = self._clock()
            if level == "master":
                state = self._state(identity_id, tx)
                if state is not None and state[0] != "desenvolvimento":
                    raise AccountError("master_only_development")
                for role in ("owner", "editor"):
                    if not self._store._has_role_in_tx(tx, identity_id, role):
                        tx.execute(
                            "INSERT INTO role_grants (identity_id, role, granted_by, granted_at) VALUES (?, ?, ?, ?)",
                            (identity_id, role, owner.identity_id, ts),
                        )
            else:
                if identity_id == owner.identity_id:
                    raise AccountError("cannot_change_self")
                if self._store._has_role_in_tx(tx, identity_id, "owner") and self._store._active_owner_count(tx) <= 1:
                    raise AccountError("last_master")
                grants = tx.execute(
                    "SELECT g.id FROM role_grants g WHERE g.identity_id = ? AND g.role IN ('owner', 'editor') "
                    "AND NOT EXISTS (SELECT 1 FROM role_revocations v WHERE v.grant_id = g.id)",
                    (identity_id,),
                ).fetchall()
                for (grant_id,) in grants:
                    tx.execute(
                        "INSERT INTO role_revocations (grant_id, revoked_by, revoked_at) VALUES (?, ?, ?)",
                        (grant_id, owner.identity_id, ts),
                    )
                self._store._revoke_identity_sessions_in_tx(tx, identity_id, owner.identity_id)
            tx.audit(owner.identity_id, "account.level", f"identity:{identity_id}", f"ok: level={level}")
        return {"id": identity_id, **self.profile(identity_id)}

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

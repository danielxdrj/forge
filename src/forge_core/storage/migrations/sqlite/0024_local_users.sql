-- Identidade local (ADR-018): login por e-mail e senha, setor e situação de cada conta.
-- Mesmas garantias do ADR-014: tudo append-only; trocar senha, mudar setor ou desativar é linha nova.
-- A identidade local usa `identities.id = 'local:<uuid>'` e um `github_id` negativo reservado
-- (a coluna é NOT NULL UNIQUE e a tabela é append-only; ver ADR-018).
CREATE TABLE local_accounts (
    identity_id TEXT PRIMARY KEY REFERENCES identities (id),
    email TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL
);
-- Só o hash (scrypt, com parâmetros e sal no próprio texto). A credencial válida é a mais
-- recente sem revogação.
CREATE TABLE local_credentials (
    id TEXT PRIMARY KEY,
    identity_id TEXT NOT NULL REFERENCES identities (id),
    password_hash TEXT NOT NULL,
    must_change INTEGER NOT NULL DEFAULT 0 CHECK (must_change IN (0, 1)),
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX local_credentials_identity ON local_credentials (identity_id, created_at);
CREATE TABLE local_credential_revocations (
    credential_id TEXT PRIMARY KEY REFERENCES local_credentials (id),
    revoked_by TEXT NOT NULL,
    revoked_at TEXT NOT NULL
);
-- Setor e situação da conta: vale a linha de maior `seq` de cada identidade.
CREATE TABLE account_states (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    identity_id TEXT NOT NULL REFERENCES identities (id),
    sector TEXT NOT NULL CHECK (sector IN ('desenvolvimento', 'ti', 'juridico', 'financeiro')),
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    set_by TEXT NOT NULL,
    set_at TEXT NOT NULL
);
CREATE INDEX account_states_identity ON account_states (identity_id, seq);
-- Conta GitHub conectada em Configurações. Só id e login públicos; nunca o token.
CREATE TABLE github_links (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    identity_id TEXT NOT NULL REFERENCES identities (id),
    github_id INTEGER NOT NULL,
    github_login TEXT NOT NULL,
    linked_at TEXT NOT NULL
);
CREATE INDEX github_links_identity ON github_links (identity_id, seq);
-- Tentativas de login por senha, para o limite por e-mail e por IP. `email_key` é um hash.
CREATE TABLE login_attempts (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    email_key TEXT NOT NULL,
    ip TEXT NOT NULL DEFAULT '',
    ok INTEGER NOT NULL CHECK (ok IN (0, 1)),
    at TEXT NOT NULL
);
CREATE INDEX login_attempts_email ON login_attempts (email_key, at);
CREATE INDEX login_attempts_ip ON login_attempts (ip, at);
CREATE TRIGGER local_accounts_no_update BEFORE UPDATE ON local_accounts BEGIN SELECT RAISE(ABORT, 'append-only'); END;
CREATE TRIGGER local_accounts_no_delete BEFORE DELETE ON local_accounts BEGIN SELECT RAISE(ABORT, 'append-only'); END;
CREATE TRIGGER local_credentials_no_update BEFORE UPDATE ON local_credentials BEGIN SELECT RAISE(ABORT, 'append-only'); END;
CREATE TRIGGER local_credentials_no_delete BEFORE DELETE ON local_credentials BEGIN SELECT RAISE(ABORT, 'append-only'); END;
CREATE TRIGGER local_credential_revocations_no_update BEFORE UPDATE ON local_credential_revocations BEGIN SELECT RAISE(ABORT, 'append-only'); END;
CREATE TRIGGER local_credential_revocations_no_delete BEFORE DELETE ON local_credential_revocations BEGIN SELECT RAISE(ABORT, 'append-only'); END;
CREATE TRIGGER account_states_no_update BEFORE UPDATE ON account_states BEGIN SELECT RAISE(ABORT, 'append-only'); END;
CREATE TRIGGER account_states_no_delete BEFORE DELETE ON account_states BEGIN SELECT RAISE(ABORT, 'append-only'); END;
CREATE TRIGGER github_links_no_update BEFORE UPDATE ON github_links BEGIN SELECT RAISE(ABORT, 'append-only'); END;
CREATE TRIGGER github_links_no_delete BEFORE DELETE ON github_links BEGIN SELECT RAISE(ABORT, 'append-only'); END;

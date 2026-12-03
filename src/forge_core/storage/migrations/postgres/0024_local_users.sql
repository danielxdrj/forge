-- Identidade local (ADR-018): login por e-mail e senha, setor e situação de cada conta.
-- Mesmas garantias do ADR-014: tudo append-only; trocar senha, mudar setor ou desativar é linha nova.
-- A identidade local usa `identities.id = 'local:<uuid>'` e um `github_id` negativo reservado
-- (a coluna é NOT NULL UNIQUE e a tabela é append-only; ver ADR-018).
CREATE TABLE local_accounts (
    identity_id text PRIMARY KEY REFERENCES identities (id),
    email text NOT NULL UNIQUE,
    name text NOT NULL DEFAULT '',
    created_by text NOT NULL,
    created_at text NOT NULL
);
-- Só o hash (scrypt, com parâmetros e sal no próprio texto). A credencial válida é a mais
-- recente sem revogação.
CREATE TABLE local_credentials (
    id text PRIMARY KEY,
    identity_id text NOT NULL REFERENCES identities (id),
    password_hash text NOT NULL,
    must_change integer NOT NULL DEFAULT 0 CHECK (must_change IN (0, 1)),
    created_by text NOT NULL,
    created_at text NOT NULL
);
CREATE INDEX local_credentials_identity ON local_credentials (identity_id, created_at);
CREATE TABLE local_credential_revocations (
    credential_id text PRIMARY KEY REFERENCES local_credentials (id),
    revoked_by text NOT NULL,
    revoked_at text NOT NULL
);
-- Setor e situação da conta: vale a linha de maior `seq` de cada identidade.
CREATE TABLE account_states (
    seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    identity_id text NOT NULL REFERENCES identities (id),
    sector text NOT NULL CHECK (sector IN ('desenvolvimento', 'ti', 'juridico', 'financeiro')),
    active integer NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    set_by text NOT NULL,
    set_at text NOT NULL
);
CREATE INDEX account_states_identity ON account_states (identity_id, seq);
-- Conta GitHub conectada em Configurações. Só id e login públicos; nunca o token.
CREATE TABLE github_links (
    seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    identity_id text NOT NULL REFERENCES identities (id),
    github_id bigint NOT NULL,
    github_login text NOT NULL,
    linked_at text NOT NULL
);
CREATE INDEX github_links_identity ON github_links (identity_id, seq);
-- Tentativas de login por senha, para o limite por e-mail e por IP. `email_key` é um hash.
CREATE TABLE login_attempts (
    seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email_key text NOT NULL,
    ip text NOT NULL DEFAULT '',
    ok integer NOT NULL CHECK (ok IN (0, 1)),
    at text NOT NULL
);
CREATE INDEX login_attempts_email ON login_attempts (email_key, at);
CREATE INDEX login_attempts_ip ON login_attempts (ip, at);
CREATE TRIGGER local_accounts_no_change BEFORE UPDATE OR DELETE ON local_accounts
FOR EACH ROW EXECUTE FUNCTION task_log_append_only();
CREATE TRIGGER local_credentials_no_change BEFORE UPDATE OR DELETE ON local_credentials
FOR EACH ROW EXECUTE FUNCTION task_log_append_only();
CREATE TRIGGER local_credential_revocations_no_change BEFORE UPDATE OR DELETE ON local_credential_revocations
FOR EACH ROW EXECUTE FUNCTION task_log_append_only();
CREATE TRIGGER account_states_no_change BEFORE UPDATE OR DELETE ON account_states
FOR EACH ROW EXECUTE FUNCTION task_log_append_only();
CREATE TRIGGER github_links_no_change BEFORE UPDATE OR DELETE ON github_links
FOR EACH ROW EXECUTE FUNCTION task_log_append_only();

-- Setor Cobrança e função da conta (decisões de 12/12/2026, plano de chamados, PR C0).
-- SQLite não altera CHECK: cada tabela com CHECK de setor é recriada com as mesmas colunas
-- (agents: 0019 + 0023; tickets: 0026; sector_area_access: 0025; account_states: 0024),
-- agora aceitando 'cobranca'. `account_states` ganha `job_role` e volta a ser append-only.
PRAGMA defer_foreign_keys = ON;

CREATE TABLE agents_new (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    scope TEXT NOT NULL CHECK (scope IN ('development', 'company_system')),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused', 'error')),
    trigger TEXT NOT NULL DEFAULT '',
    engine TEXT NOT NULL DEFAULT '',
    permissions_read TEXT NOT NULL DEFAULT '[]',
    permissions_write TEXT NOT NULL DEFAULT '[]',
    permissions_denied TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    sector TEXT NOT NULL DEFAULT 'desenvolvimento'
        CHECK (sector IN ('desenvolvimento', 'ti', 'juridico', 'financeiro', 'cobranca'))
);
INSERT INTO agents_new (id, name, description, scope, status, trigger, engine, permissions_read,
    permissions_write, permissions_denied, created_at, updated_at, sector)
SELECT id, name, description, scope, status, trigger, engine, permissions_read,
    permissions_write, permissions_denied, created_at, updated_at, sector FROM agents;
DROP TABLE agents;
ALTER TABLE agents_new RENAME TO agents;

CREATE TABLE tickets_new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    origin_sector TEXT NOT NULL
        CHECK (origin_sector IN ('desenvolvimento', 'ti', 'juridico', 'financeiro', 'cobranca')),
    target TEXT NOT NULL CHECK (target IN ('desenvolvimento', 'ti', 'juridico', 'financeiro', 'cobranca')),
    system TEXT NOT NULL DEFAULT '',
    item TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'aberto'
        CHECK (status IN ('aberto', 'em_andamento', 'resolvido', 'sem_acao', 'nao_era_problema')),
    created_by TEXT NOT NULL REFERENCES identities (id),
    created_by_login TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL DEFAULT '',
    issue_url TEXT NOT NULL DEFAULT '',
    issue_repo TEXT NOT NULL DEFAULT ''
);
INSERT INTO tickets_new (id, origin_sector, target, system, item, title, description, status, created_by,
    created_by_login, created_at, updated_at, updated_by, issue_url, issue_repo)
SELECT id, origin_sector, target, system, item, title, description, status, created_by,
    created_by_login, created_at, updated_at, updated_by, issue_url, issue_repo FROM tickets;
DROP TABLE tickets;
ALTER TABLE tickets_new RENAME TO tickets;
CREATE INDEX tickets_target ON tickets (target, status);
CREATE INDEX tickets_origin ON tickets (origin_sector, created_at);

CREATE TABLE sector_area_access_new (
    sector TEXT NOT NULL CHECK (sector IN ('desenvolvimento', 'ti', 'juridico', 'financeiro', 'cobranca')),
    tab TEXT NOT NULL,
    enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (sector, tab)
);
INSERT INTO sector_area_access_new (sector, tab, enabled, updated_at, updated_by)
SELECT sector, tab, enabled, updated_at, updated_by FROM sector_area_access;
DROP TABLE sector_area_access;
ALTER TABLE sector_area_access_new RENAME TO sector_area_access;

-- '' = conta anterior a esta migration (tratada como colaborador).
CREATE TABLE account_states_new (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    identity_id TEXT NOT NULL REFERENCES identities (id),
    sector TEXT NOT NULL CHECK (sector IN ('desenvolvimento', 'ti', 'juridico', 'financeiro', 'cobranca')),
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    set_by TEXT NOT NULL,
    set_at TEXT NOT NULL,
    job_role TEXT NOT NULL DEFAULT '' CHECK (job_role IN ('', 'gerente', 'subgerente', 'colaborador'))
);
INSERT INTO account_states_new (seq, identity_id, sector, active, set_by, set_at)
SELECT seq, identity_id, sector, active, set_by, set_at FROM account_states;
DROP TABLE account_states;
ALTER TABLE account_states_new RENAME TO account_states;
CREATE INDEX account_states_identity ON account_states (identity_id, seq);
CREATE TRIGGER account_states_no_update BEFORE UPDATE ON account_states BEGIN SELECT RAISE(ABORT, 'append-only'); END;
CREATE TRIGGER account_states_no_delete BEFORE DELETE ON account_states BEGIN SELECT RAISE(ABORT, 'append-only'); END;

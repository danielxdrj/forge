-- Setor de TI: o CHECK de `agents.sector` passa a aceitar 'ti'.
-- SQLite não altera CHECK: a tabela é recriada com as mesmas colunas (0019 + 0023).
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
    sector TEXT NOT NULL DEFAULT 'desenvolvimento' CHECK (sector IN ('desenvolvimento', 'ti', 'juridico', 'financeiro'))
);
INSERT INTO agents_new (id, name, description, scope, status, trigger, engine, permissions_read,
    permissions_write, permissions_denied, created_at, updated_at, sector)
SELECT id, name, description, scope, status, trigger, engine, permissions_read,
    permissions_write, permissions_denied, created_at, updated_at, sector FROM agents;
PRAGMA defer_foreign_keys = ON;
DROP TABLE agents;
ALTER TABLE agents_new RENAME TO agents;

-- Chamados entre setores. Destino 'ti' fica só no Forge; destino 'desenvolvimento' pode virar
-- issue quando o dev clicar em "Criar issue" (issue_url/issue_repo preenchidos nesse momento).
CREATE TABLE tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    origin_sector TEXT NOT NULL CHECK (origin_sector IN ('desenvolvimento', 'ti', 'juridico', 'financeiro')),
    target TEXT NOT NULL CHECK (target IN ('ti', 'desenvolvimento')),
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
CREATE INDEX tickets_target ON tickets (target, status);
CREATE INDEX tickets_origin ON tickets (origin_sector, created_at);
-- Abas liberadas por setor (orquestração de setores). Sem linha = liberada.
CREATE TABLE sector_area_access (
    sector TEXT NOT NULL CHECK (sector IN ('desenvolvimento', 'ti', 'juridico', 'financeiro')),
    tab TEXT NOT NULL,
    enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (sector, tab)
);

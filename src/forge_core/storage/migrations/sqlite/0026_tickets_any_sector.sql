-- O Desenvolvimento passa a abrir chamado para qualquer setor: o destino aceita todos eles.
-- SQLite não altera CHECK: a tabela é recriada com as mesmas colunas da 0025.
CREATE TABLE tickets_new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    origin_sector TEXT NOT NULL CHECK (origin_sector IN ('desenvolvimento', 'ti', 'juridico', 'financeiro')),
    target TEXT NOT NULL CHECK (target IN ('desenvolvimento', 'ti', 'juridico', 'financeiro')),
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

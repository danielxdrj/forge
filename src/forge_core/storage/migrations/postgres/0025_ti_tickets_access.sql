-- Setor de TI: o CHECK de `agents.sector` passa a aceitar 'ti'.
ALTER TABLE agents DROP CONSTRAINT IF EXISTS agents_sector_check;
ALTER TABLE agents ADD CONSTRAINT agents_sector_check CHECK (sector IN ('desenvolvimento', 'ti', 'juridico', 'financeiro'));

-- Chamados entre setores. Destino 'ti' fica só no Forge; destino 'desenvolvimento' pode virar
-- issue quando o dev clicar em "Criar issue" (issue_url/issue_repo preenchidos nesse momento).
CREATE TABLE tickets (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    origin_sector text NOT NULL CHECK (origin_sector IN ('desenvolvimento', 'ti', 'juridico', 'financeiro')),
    target text NOT NULL CHECK (target IN ('ti', 'desenvolvimento')),
    system text NOT NULL DEFAULT '',
    item text NOT NULL DEFAULT '',
    title text NOT NULL,
    description text NOT NULL DEFAULT '',
    status text NOT NULL DEFAULT 'aberto'
        CHECK (status IN ('aberto', 'em_andamento', 'resolvido', 'sem_acao', 'nao_era_problema')),
    created_by text NOT NULL REFERENCES identities (id),
    created_by_login text NOT NULL DEFAULT '',
    created_at text NOT NULL,
    updated_at text NOT NULL,
    updated_by text NOT NULL DEFAULT '',
    issue_url text NOT NULL DEFAULT '',
    issue_repo text NOT NULL DEFAULT ''
);
CREATE INDEX tickets_target ON tickets (target, status);
CREATE INDEX tickets_origin ON tickets (origin_sector, created_at);
-- Abas liberadas por setor (orquestração de setores). Sem linha = liberada.
CREATE TABLE sector_area_access (
    sector text NOT NULL CHECK (sector IN ('desenvolvimento', 'ti', 'juridico', 'financeiro')),
    tab text NOT NULL,
    enabled integer NOT NULL CHECK (enabled IN (0, 1)),
    updated_at text NOT NULL,
    updated_by text NOT NULL DEFAULT '',
    PRIMARY KEY (sector, tab)
);

-- Setor Cobrança e função da conta (decisões de 12/12/2026, plano de chamados, PR C0).
-- Os CHECKs de setor passam a aceitar 'cobranca'. A função (gerente, subgerente, colaborador)
-- fica em `account_states`, que continua append-only: mudar a função é linha nova.
ALTER TABLE agents DROP CONSTRAINT IF EXISTS agents_sector_check;
ALTER TABLE agents ADD CONSTRAINT agents_sector_check
    CHECK (sector IN ('desenvolvimento', 'ti', 'juridico', 'financeiro', 'cobranca'));

ALTER TABLE tickets DROP CONSTRAINT IF EXISTS tickets_origin_sector_check;
ALTER TABLE tickets ADD CONSTRAINT tickets_origin_sector_check
    CHECK (origin_sector IN ('desenvolvimento', 'ti', 'juridico', 'financeiro', 'cobranca'));
ALTER TABLE tickets DROP CONSTRAINT IF EXISTS tickets_target_check;
ALTER TABLE tickets ADD CONSTRAINT tickets_target_check
    CHECK (target IN ('desenvolvimento', 'ti', 'juridico', 'financeiro', 'cobranca'));

ALTER TABLE sector_area_access DROP CONSTRAINT IF EXISTS sector_area_access_sector_check;
ALTER TABLE sector_area_access ADD CONSTRAINT sector_area_access_sector_check
    CHECK (sector IN ('desenvolvimento', 'ti', 'juridico', 'financeiro', 'cobranca'));

ALTER TABLE account_states DROP CONSTRAINT IF EXISTS account_states_sector_check;
ALTER TABLE account_states ADD CONSTRAINT account_states_sector_check
    CHECK (sector IN ('desenvolvimento', 'ti', 'juridico', 'financeiro', 'cobranca'));
-- '' = conta anterior a esta migration (tratada como colaborador).
ALTER TABLE account_states ADD COLUMN job_role text NOT NULL DEFAULT ''
    CHECK (job_role IN ('', 'gerente', 'subgerente', 'colaborador'));

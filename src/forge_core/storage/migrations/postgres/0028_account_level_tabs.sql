-- Nível admin, áreas por pessoa e exclusão de conta (Usuários por setor, 18/12/2026).
-- `account_states` continua append-only: mudar nível, áreas ou excluir é linha nova.
-- level: '' = conta anterior (master vem do papel owner; editor sem nível = admin de Desenvolvimento).
ALTER TABLE account_states ADD COLUMN level text NOT NULL DEFAULT ''
    CHECK (level IN ('', 'admin', 'usuario'));
-- tabs: abas liberadas para a pessoa, separadas por vírgula. NULL = segue o padrão do setor.
ALTER TABLE account_states ADD COLUMN tabs text;
-- removed: conta excluída. Fica inativa e sai das listas; o histórico continua no banco.
ALTER TABLE account_states ADD COLUMN removed integer NOT NULL DEFAULT 0 CHECK (removed IN (0, 1));

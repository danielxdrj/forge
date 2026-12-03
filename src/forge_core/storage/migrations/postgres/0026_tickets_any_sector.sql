-- O Desenvolvimento passa a abrir chamado para qualquer setor: o destino aceita todos eles.
ALTER TABLE tickets DROP CONSTRAINT tickets_target_check;
ALTER TABLE tickets ADD CONSTRAINT tickets_target_check
    CHECK (target IN ('desenvolvimento', 'ti', 'juridico', 'financeiro'));

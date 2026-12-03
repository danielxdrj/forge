-- Provisionamento OPCIONAL de papéis do PostgreSQL (execute como dono/superuser, DEPOIS das migrações).
-- Substitua os placeholders; o valor do segredo fica fora do Git.
--   <PAPEL_APP>   papel escritor usado em FORGE_DATABASE_URL
--   <SEGREDO_APP> senha do papel escritor
--   <BANCO>       nome do banco
-- O dono/migrador (FORGE_DATABASE_MIGRATION_URL) é quem cria as tabelas e continua dono delas.
CREATE ROLE <PAPEL_APP> LOGIN PASSWORD '<SEGREDO_APP>' NOSUPERUSER NOCREATEDB NOCREATEROLE;
GRANT CONNECT ON DATABASE <BANCO> TO <PAPEL_APP>;
GRANT USAGE ON SCHEMA public TO <PAPEL_APP>;
GRANT SELECT, INSERT ON audit_log, task_history, task_changes, stages, agent_runs, approval_consumptions TO <PAPEL_APP>;
GRANT SELECT, INSERT, UPDATE ON tasks, jobs, task_dependencies, projects, repositories, drafts TO <PAPEL_APP>;
GRANT SELECT ON schema_migrations TO <PAPEL_APP>;
-- Autenticação humana (0009): só leitura e inserção; revogação é linha nova, nunca UPDATE/DELETE.
-- drafts: UPDATE para status; task_links: INSERT (vínculo novo, sem UPDATE). DELETE nas duas só pela exclusão de issue, abaixo.
-- sessions: INSERT com expires_at na criação; renovação deslizante é INSERT em session_renewals.
GRANT SELECT, INSERT ON identities, bootstrap_owner, role_grants, role_revocations, sessions, session_revocations, session_renewals, approval_grants, grant_consumptions, dispatch_requests, task_links TO <PAPEL_APP>;
GRANT USAGE ON SEQUENCE role_grants_id_seq, approval_grants_id_seq TO <PAPEL_APP>;
-- Conexões: cadastro substituível (CRUD).
GRANT SELECT, INSERT, UPDATE, DELETE ON connections, connection_hosts TO <PAPEL_APP>;
-- Notas manuais da Investigação (CRUD). O conteúdo não vai para audit_log.
GRANT SELECT, INSERT, UPDATE, DELETE ON investigation_notes TO <PAPEL_APP>;
-- Issues concluídas importadas (somente leitura no GitHub). Upsert no Forge.
GRANT SELECT, INSERT, UPDATE ON completed_issues TO <PAPEL_APP>;
-- Exclusão de issue (só owner, com confirmação exata): apaga o rascunho, os vínculos e o cache local da issue.
GRANT DELETE ON drafts, task_links, completed_issues TO <PAPEL_APP>;
-- Catálogo/governança da aba Agentes (0019): cadastro e aprovação. Sem DELETE.
GRANT SELECT, INSERT, UPDATE ON agents, agent_approvals TO <PAPEL_APP>;
-- Execuções do catálogo: append-only (sem UPDATE/DELETE).
GRANT SELECT, INSERT ON agent_executions TO <PAPEL_APP>;
-- Passos de cada execução (0023): append-only, gravados junto com a execução.
GRANT SELECT, INSERT ON agent_execution_events TO <PAPEL_APP>;
-- Radar de prioridades (0020): histórico append-only (sem UPDATE/DELETE).
GRANT SELECT, INSERT ON radar_reports TO <PAPEL_APP>;
-- Configurações do painel (0022): o owner altera pela tela. Sem DELETE.
GRANT SELECT, INSERT, UPDATE ON app_settings TO <PAPEL_APP>;
-- Identidade local (0024, ADR-018): append-only; trocar senha, setor ou situação é linha nova.
GRANT SELECT, INSERT ON local_accounts, local_credentials, local_credential_revocations, account_states, github_links, login_attempts TO <PAPEL_APP>;
GRANT USAGE ON SEQUENCE account_states_seq_seq, github_links_seq_seq, login_attempts_seq_seq TO <PAPEL_APP>;
-- Chamados e abas liberadas por setor (0025). Sem DELETE.
GRANT SELECT, INSERT, UPDATE ON tickets, sector_area_access TO <PAPEL_APP>;
GRANT USAGE ON SEQUENCE tickets_id_seq TO <PAPEL_APP>;
-- DELETE só em: connections, connection_hosts, investigation_notes, drafts, task_links, completed_issues
-- (a mesma lista de WRITER_MAY_DELETE em reprovision.py). Sem DELETE nas demais: projeto e repositório
-- são desativados (active=0), nunca apagados.
-- Sem UPDATE/DELETE/TRUNCATE em audit_log e sem ser dono de nenhuma tabela.

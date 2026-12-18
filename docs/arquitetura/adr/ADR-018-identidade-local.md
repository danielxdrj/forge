# ADR-018: identidade local (e-mail e senha), nível e setor

- **Status:** Proposto (03/12/2026). Passa a Aceito com a aprovação do PR pelo responsável.
- **Data:** 2026-12-03.
- **Relaciona:** ADR-014 (autenticação humana, que este ADR complementa sem desfazer), ADR-017
  (painel web), ADR-005 (segredos fora do Git), [`PLANO_MESTRE.md`](../../PLANO_MESTRE.md) seção 4.

## Contexto

Até aqui só entrava no Forge quem tinha conta no GitHub (device flow, ADR-014). Os setores que
vão usar o painel (TI, Jurídico, Financeiro) não têm GitHub e não precisam ter. O plano mestre
previa login próprio na Fase 2; a parte de e-mail e senha foi adiantada para os setores poderem
abrir chamados e acompanhar as automações.

## Decisões

- **D1. Conta local.** Uma conta é uma linha em `identities` com id `local:<uuid>` mais uma linha
  em `local_accounts` (e-mail único, nome). `identities.github_id` é `NOT NULL UNIQUE` e a tabela
  é append-only; para não reconstruí-la, a conta local recebe um **número negativo reservado**
  nessa coluna. O GitHub nunca emite id negativo, então não há colisão com contas reais.
- **D2. Senha.** Hash **scrypt** da biblioteca padrão (`hashlib`, N=2^15, r=8, p=1, sal de 16
  bytes), com os parâmetros gravados junto do hash. O plano previa argon2id, que exige uma
  dependência nova; scrypt dá proteção equivalente para este uso e não acrescenta dependência.
  Trocar para argon2id depois é só gravar credencial nova no próximo login. A senha tem de 8 a
  128 caracteres e não pode ser igual ao e-mail. Nenhuma senha vai para log, auditoria, prompt,
  teste ou commit.
- **D3. Append-only.** `local_accounts`, `local_credentials`, `local_credential_revocations`,
  `account_states` e `github_links` só aceitam INSERT (gatilhos nos dois dialetos e grants sem
  UPDATE/DELETE no Postgres). Trocar a senha grava credencial nova e revoga a anterior; trocar
  setor ou desativar grava uma linha nova em `account_states`, e vale a mais recente.
- **D4. Nível e setor.** Dois níveis:
  - **master**: papéis `owner` + `editor` do ADR-014, que continuam sendo a única fonte de
    permissão de escrita. Só existe no setor Desenvolvimento. O último master ativo não pode ser
    rebaixado nem desativado.
  - **usuário**: nenhum papel; só um setor (`ti`, `juridico`, `financeiro` ou `desenvolvimento`).
    Lê os chamados e os agentes do próprio setor e abre chamados. Não altera agente, tarefa,
    conexão nem configuração.
  O CHECK de `role_grants` não muda. O que cada setor enxerga é decidido no servidor
  (`sectors/access.py`), nunca só na tela.
- **D4.1 Nível admin e áreas por pessoa (18/12/2026, migration `0028`).** A ordem passa a ser
  master -> admin -> usuário, gravada em `account_states.level` (append-only como o resto):
  - **admin de Desenvolvimento** trabalha como dev (papel `editor`, vê todos os setores) e cria
    ou edita usuário e admin em qualquer setor. Não cria master nem mexe em master.
  - **admin de outro setor** cria e edita só usuário do próprio setor, e só libera para os outros
    as abas que ele mesmo tem.
  - **usuário** de Desenvolvimento (ex.: dev júnior) recebe o papel `editor`, porque os serviços
    de Tarefas e Investigação o exigem, mas a API libera só as rotas das abas dele
    (`web/app.py`, `_tab_denied`). Os demais usuários continuam sem papel.
  - Cada pessoa pode ter as próprias abas (`account_states.tabs`); sem escolha, vale o padrão do
    setor da orquestração. Trocar de setor volta ao padrão do setor novo.
  - Excluir é uma linha com `removed = 1`: a conta fica inativa, perde os papéis, sai das listas
    e o e-mail continua reservado. Nada é apagado.
  - Conta anterior à `0028` com o papel `editor` e sem nível conta como admin de Desenvolvimento,
    para não perder acesso.
- **D5. Sem conta pronta.** Não há usuário nem senha padrão. O primeiro master nasce pela CLI
  dentro do container (`python -m forge_core.auth.cli user-create`), com a senha digitada na
  hora (`getpass`). Quem tem o terminal do container já controla a instalação, a mesma premissa
  do `bootstrap` do ADR-014. As demais contas são criadas pelo master na tela, com senha
  provisória e **troca obrigatória no primeiro acesso** (até trocar, a API responde
  `password_change_required`). Redefinir a senha de alguém volta a exigir a troca.
- **D6. Login.** `POST /api/auth/login/password` abre a mesma sessão do ADR-014 (cookie HttpOnly,
  só o hash do token no banco, CSRF, prazo e renovação iguais). A resposta é idêntica para e-mail
  inexistente e senha errada, e o tempo é equalizado com um hash fictício. Depois de 5 erros por
  e-mail ou 30 por IP em 15 minutos, o login fica bloqueado nessa janela (`login_attempts` guarda
  só um resumo do e-mail, não o e-mail). Conta desativada perde as sessões abertas na requisição
  seguinte.
- **D7. GitHub vira vínculo.** A conexão com o GitHub sai da tela de entrada e vai para
  Configurações › GitHub, visível só para Desenvolvimento. "Conectar" usa o device flow de sempre
  e grava em `github_links` qual conta GitHub pertence à pessoa. O token continua descartado
  depois de `/user` (ADR-014). As issues seguem saindo pelo `gh` da instalação; criar issue e
  commit em nome de cada dev exigiria guardar token por pessoa e fica como decisão D-13.
- **D8. Leitura externa.** O papel `forge_readonly` não lê `local_credentials` nem
  `login_attempts`.

## O que fica para depois (continua na Fase 2)

- 2FA por TOTP. **Obrigatório antes de o Forge sair da máquina local** (Fase 3).
- Convite e "esqueci a senha" por e-mail (dependem do provedor, D-04). Hoje quem redefine é o
  master.
- Lista de sessões ativas com "encerrar", prazo absoluto de sessão.
- Remover de vez a entrada direta pelo GitHub (D-02): a rota antiga continua existindo para as
  contas criadas antes deste ADR.

## Alternativas

| Opção | Por que não |
| --- | --- |
| Contas de teste com senha fixa no código | Senha no Git; proibido pelo `AGENTS.md`. |
| Nova tabela de identidades só para contas locais | Duplicaria sessão, papéis e auditoria, que referenciam `identities`. |
| Reconstruir `identities` para aceitar `github_id` nulo | Tabela append-only com gatilhos; migração arriscada para um ganho só estético. |
| argon2id já | Dependência nova (`argon2-cffi`) que precisa de aprovação; scrypt atende. |
| Papel novo `usuario` em `role_grants` | Mexe no CHECK de uma tabela de auth; "sem papel" já significa "não escreve". |

## Consequências

- Setores sem GitHub entram no Forge, com acesso limitado no servidor.
- O Forge passa a guardar hash de senha: backup do banco e o volume do Postgres ficam mais
  sensíveis. A regra de não expor o painel fora de `127.0.0.1` continua até a Fase 3.
- Sem 2FA e sem HTTPS, este login **não** é suficiente para um servidor acessível pela rede.

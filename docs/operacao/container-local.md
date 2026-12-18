# Runbook: container local do Forge (ADR-017)

Painel e Core no Docker Compose `forge`. Um comando sobe Postgres 16, o backend JSON e o `forge_frontend` (nginx) em `http://127.0.0.1:8090`. A origem do navegador é só essa: a UI estática e `/api/` no mesmo host.

**Não** use o `docker-compose.yml` legado para isto. **Não** publique o Postgres em `0.0.0.0`. O backend **não** publica a 8091 no host (só o nginx alcança `forge_backend:8091` na rede compose).

## Conflito na porta 5433

O padrão deste compose é `127.0.0.1:5433`. O [`docker-compose.dev.yml`](../../docker-compose.dev.yml) (projeto `forge_dev`, ADR-004) **também** publica Postgres em `127.0.0.1:5433`. Os dois **não** podem estar no ar nessa porta.

- Parar o compose de dev: `docker compose -f docker-compose.dev.yml down`
- Ou mudar só o painel: `$env:FORGE_PG_HOST_PORT = "5434"` (PowerShell) / `FORGE_PG_HOST_PORT=5434` (bash)

Nenhum job de CI usa `docker-compose.dev.yml`; os testes de Postgres sobem um serviço efêmero na 5432 do runner.

CI e testes unitários **não** chamam GitHub nem Cursor reais.

## Variáveis (só no ambiente, nunca no Git)

| Nome | Uso |
| --- | --- |
| `FORGE_PG_OWNER_PASSWORD` | dono/migrador (`forge_owner`); `POSTGRES_PASSWORD_FILE` |
| `FORGE_PG_APP_PASSWORD` | escritor `forge_app` |
| `FORGE_PG_READONLY_PASSWORD` | leitor `forge_readonly` (HeidiSQL/DBeaver). **Obrigatória**: primeiro boot falha fechado se faltar ou estiver vazia |
| `FORGE_GITHUB_CLIENT_ID` | client id **público** do OAuth App com Device Flow |
| `FORGE_PG_HOST_PORT` | porta do Postgres no loopback do host (padrão `5433`) |
| `FORGE_FRONTEND_HOST_PORT` | origem do navegador (padrão `8090`). O compose interpola essa porta em `FORGE_WEB_HOSTS`. Se você definir `FORGE_WEB_HOSTS` à mão, inclua `127.0.0.1:<porta>` e `localhost:<porta>` |
| `FORGE_SESSION_TTL_SECONDS` | prazo da sessão web/CLI (padrão 7 dias; mínimo 60, máximo 604800) |
| `FORGE_CURSOR_MODEL` | opcional; modelo da assinatura Cursor (sem default de custo) |
| `FORGE_CONNECTIONS_KEY` | chave Fernet da área Conexões (opcional). Sem ela o painel sobe, mas `/conexoes` fica desligada |
| `FORGE_OBSIDIAN_VAULT` | caminho **dentro do container** do vault Obsidian (ex.: `/vault`). Sem isto, ou sem allowlist, a Teia mostra o vault desligado; notas manuais e o restante do painel seguem |
| `FORGE_OBSIDIAN_ALLOW` | pastas relativas permitidas, separadas por vírgula (ex.: `Forge,Projetos`). Sem ela o vault fica desligado |
| `FORGE_GRAPH_DIR` | diretório dos `graph.json` no container (padrão `/graphs`, volume `forge_graphs`) |
| `FORGE_GRAPH_POLL_SECONDS` | intervalo do poll de releases (padrão `3600`; `0` desliga o loop e mantém só o passo na subida) |
| `FORGE_GRAPH_NODE_LIMIT` | teto de nós da Teia combinada (padrão `500`, entre 50 e 5000) |
| `FORGE_GRAPH_EDGE_LIMIT` | teto de arestas da Teia combinada (padrão `1500`, entre 100 e 20000) |
| `FORGE_ANTHROPIC_API_KEY` | chave da API da Anthropic (opcional). Vazia = opção "API da Anthropic" desligada na tela. O entrypoint grava em `/run/secrets/forge_anthropic_api_key` (0600) e remove a variável antes do uvicorn |
| `FORGE_RADAR_STALE_DAYS` | dias sem atividade para uma issue contar como parada (padrão `14`, entre 1 e 365) |
| `FORGE_RADAR_TIMEZONE` | fuso IANA da agenda do radar (padrão `America/Sao_Paulo`). Liga/desliga e horário ficam no agente (Agentes → Radar de prioridades) |
| `FORGE_GRAPH_EXTRACT_TIMEOUT` | teto em segundos do `graphify extract` (padrão `1800`, entre 60 e 7200). Monólitos grandes levam ~2 min |

A senha **não** vai para arquivo no repositório. O Postgres lê `secrets.environment`. O `forge_backend` é `read_only: true`; Compose v2 recusa `secrets.environment` nesse caso (`file is the sole supported option`). **Plano B:** tmpfs em `/run/secrets` (mode 0700, uid/gid 1000); o entrypoint grava as senhas da env em arquivos 0600 nesse tmpfs e remove as variáveis do processo antes do uvicorn. O código continua lendo de arquivo. Residual: `docker inspect` ainda mostra a env configurada no serviço. Ainda precisa ser validado no Windows (Docker Desktop).

A senha de cada papel é gravada no volume `forge_pgdata` no **primeiro boot**. Depois disso, mudar é `ALTER ROLE ... PASSWORD` (não basta trocar a env e reiniciar).

Não passe URL de banco nem senha na linha de comando. O `auth.cli` dentro do container monta as URLs a partir de `/run/secrets`.

## PowerShell (Windows) — ponta a ponta

```powershell
$env:FORGE_PG_OWNER_PASSWORD = '<SEGREDO>'
$env:FORGE_PG_APP_PASSWORD = '<SEGREDO>'
$env:FORGE_PG_READONLY_PASSWORD = '<SEGREDO>'
$env:FORGE_GITHUB_CLIENT_ID = '<CLIENT_ID_PUBLICO_DO_OAUTH_APP>'
# opcional: $env:FORGE_PG_HOST_PORT = '5434'
# opcional: $env:FORGE_CURSOR_MODEL = '<MODELO_DA_ASSINATURA>'
# opcional, área Conexões: $env:FORGE_CONNECTIONS_KEY = (python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
Set-Location <CAMINHO_DO_REPO>
docker compose -f docker-compose.forge.yml up -d --build
```

Bash equivalente: exporte as mesmas variáveis e rode o `docker compose`.

## Login gh e Cursor CLI (dentro do container, como usuário `forge`)

As ferramentas estão **na imagem**. Credenciais ficam no volume `forge_cli_home` (`HOME` do usuário `forge`, uid 1000). Não monte keyring, `HOME`/`APPDATA` nem `docker.sock` do Windows. **Não** use `docker compose exec -u 0`: `gh`, `cursor-agent` e `python -m forge_core.auth.cli` correm como `forge`.

```powershell
docker compose -f docker-compose.forge.yml exec forge_backend gh auth login -s project
# se o login já existir sem o escopo:
docker compose -f docker-compose.forge.yml exec forge_backend gh auth refresh -s project
docker compose -f docker-compose.forge.yml exec forge_backend cursor-agent login
docker compose -f docker-compose.forge.yml exec forge_backend claude
```

Login Claude Code: assinatura (sem `ANTHROPIC_API_KEY`). Credenciais em `forge_claude` (`~/.claude`, uid 1000).

Siga o device flow que o comando mostrar. Sem `GH_TOKEN` / `GITHUB_TOKEN`. O `gh` grava o token **em texto puro** no volume `forge_cli_home`. Risco aceito: é um volume Docker próprio desta instalação. **Nunca** monte o keyring, `HOME` ou `%APPDATA%` do host.

A sessão Forge (web e `python -m forge_core.auth.cli`) também vive nesse volume (`/home/forge/.config/forge/session`, permissão 0600, só o token de sessão do Forge — sem token GitHub). Logout web ou `python -m forge_core.auth.cli logout` invalida a sessão no banco e apaga o arquivo. Restart do container **não** pede login de novo enquanto a sessão valer (padrão 7 dias).

Se um volume antigo `forge_cli_home` estiver com dono root: uma vez, `docker compose -f docker-compose.forge.yml exec -u 0 forge_backend chown -R forge:forge /home/forge`. Volume **novo** já nasce com uid 1000.

## Bootstrap do owner e papel editor

O owner **não** implica editor. Quem vai criar tarefas precisa dos dois. O device flow da CLI corre no `bootstrap` e no primeiro `whoami`/`grant`; os comandos seguintes reusam o arquivo de sessão no volume. O id tem de ser o da conta que autorizar. **Não** informe `FORGE_DATABASE_URL` nem senha neste `exec`:

```powershell
docker compose -f docker-compose.forge.yml exec forge_backend python -m forge_core.auth.cli bootstrap --expect-github-id <ID_NUMERICO>
docker compose -f docker-compose.forge.yml exec forge_backend python -m forge_core.auth.cli grant --github-id <ID_NUMERICO> --role editor
```

## Primeiro master e contas dos setores (ADR-018)

O painel entra por **e-mail e senha**. Não existe conta nem senha pronta: o primeiro master é
criado por comando, e a senha é digitada na hora (não aparece na tela nem fica no histórico).
**Não** passe a senha como argumento nem por variável de ambiente:

```powershell
docker compose -f docker-compose.forge.yml exec forge_backend python -m forge_core.auth.cli user-create --email <SEU_EMAIL> --name "<SEU NOME>" --sector desenvolvimento --level master
```

Depois, já logado como master, crie as contas dos setores em **Configurações › Usuários e
permissões › Novo usuário** (e-mail, setor e uma senha provisória). No primeiro acesso a pessoa
é obrigada a trocar a senha. "Redefinir senha" na mesma tela vale para quem esqueceu.

- **Master** (só Desenvolvimento) vê e altera tudo. Só o master cria outro master.
- **Admin** gerencia pessoas na aba **Usuários** do setor. O de Desenvolvimento trabalha como
  dev e cria usuário e admin em qualquer setor; o dos outros setores cria só usuário do próprio
  setor e só libera as áreas que ele mesmo tem.
- **Usuário** vê só as áreas marcadas para ele, sem gerenciar ninguém. Um dev júnior é um
  usuário de Desenvolvimento com, por exemplo, Chamados, E-mail, Tarefas e Investigação.
- Sem áreas marcadas, a pessoa segue o padrão do setor: todo setor começa só com
  **Chamados**, e o master muda o padrão em **Configurações › Orquestração de setores**.
- Depois de criada, a conta pode mudar de áreas, nível e setor, ser desativada ou excluída.
  Excluir não apaga o histórico, e o e-mail não pode ser reaproveitado.
- A conta do GitHub de cada dev é ligada em **Configurações › GitHub › Conectar**. As issues
  continuam saindo pelo `gh` logado no container (seção acima).
- Depois de 5 senhas erradas, a conta fica bloqueada por 15 minutos.

O `bootstrap` por GitHub da seção anterior continua valendo para instalações antigas; numa
instalação nova, o `user-create` basta.

## Abrir o painel e criar uma tarefa

```powershell
Start-Process 'http://127.0.0.1:8090'
```

1. **Entrar** com o e-mail e a senha (seção anterior).
2. `/api/auth/whoami` (via UI) lista login e papéis (canto direito da barra superior). Sem `editor`, a tela de tarefas explica que o owner não basta. A barra esquerda troca Tarefas, Investigação (notas manuais por issue), Teia de contexto (grafo combinado em `/api/context-graph`) e, só para o papel **owner**, Conexões.
3. **Nova tarefa**: escolha um repositório da allowlist (org `ferreiraeborzone`), cole o contexto escrito (máx. 64 KiB; sem imagem) e **Gerar rascunho**.
4. Confira a pré-visualização. Comportamento esperado e Critérios de aceite vêm preenchidos mesmo com contexto curto, com prefixo `_Sugestão (revise):_` quando forem inferência. Só Objetivo pode ficar `[PENDENTE]`, e só se o contexto estiver vazio. Edite o corpo na própria prévia (textarea) ou complemente o contexto e **Gerar de novo**. Tipo, prioridade e size vêm sugeridos pelo gerador (opções do board IT Backlog, projeto 13); troque só se quiser. Se `/api/board/fields` falhar (ex.: gh sem escopo `project`), a tela mostra o erro real, não selects vazios.
5. **Confirmar e publicar**: o backend recusa se o `preview_hash` mudou (`409 diff_changed`) ou se ainda houver `[PENDENTE]` real (`400 pending_fields`). Sugestões `_Sugestão (revise):_` não bloqueiam. Issue, item do board e branch entram em `task_links`. Se falhar no meio, **Confirmar** de novo retoma; não duplica a issue.
6. A lista tem duas visões: **Publicadas** (com link da issue, nova aba) e **Rascunhos** (nunca publicados). **Descartar** um rascunho faz `POST /api/tasks/{id}/discard` (CSRF + editor), muda o status para `cancelado` sem apagar e registra no `audit_log`. Rascunhos cancelados saem da visão padrão.

O token GitHub não é gravado. A sessão Forge vai num cookie HttpOnly, SameSite=Strict, Path=/, prazo padrão 7 dias (renovação deslizante) e na tabela `sessions` (`token_hash`). CSRF: cookie legível `forge_csrf` + cabeçalho `X-CSRF-Token` em todo não-GET. Sem script inline (CSP `default-src 'self'`).

## Vault Obsidian e grafos Graphify

Notas manuais da aba **Investigação** ficam no Postgres do Forge (`investigation_notes`). Não dependem do vault. Editor ou owner cria/edita/apaga; o `audit_log` registra só `note:{id}` e `bytes=N`, nunca o corpo.

O vault Obsidian é opcional. Sem `FORGE_OBSIDIAN_VAULT` ou sem `FORGE_OBSIDIAN_ALLOW`, `/api/vault` e a Teia omitem nós de vault; notas manuais, issues, PRs e o código Graphify continuam. A aba Teia chama `GET /api/context-graph` (editor ou owner; 401/403 para os demais): nós de arquivo/módulo/classe, issues concluídas, PRs, notas manuais e, se o vault estiver ligado, só título e caminho relativo das notas da allowlist (`realpath`, sem symlink, sem corpo). Arestas: issue→arquivos tocados, issue→PR, nota→issue, `[[links]]` entre notas permitidas, imports/calls do Graphify. Grafos grandes agregam funções (e classes, se ainda passar do teto) e cortam em `FORGE_GRAPH_NODE_LIMIT` / `FORGE_GRAPH_EDGE_LIMIT`, com `truncated: true`. A UI desenha o grafo em canvas (d3-force vendido: repulsão, molas, centro, colisão, `forceX`/`forceY` por repo; zoom na roda, pan no fundo, arraste do nó, painel ao clicar). Issues trazem `labels`, `prs`, `url`; arquivos trazem `path` e `url`. Sem corpo de nota. Sem CDN; CSP `'self'`.

### Bind mount no Windows (caminho de exemplo)

O vault **inteiro** entra somente leitura em `/vault`. Só a pasta `Forge/` é remontada por cima com escrita (o helper de escrita da fase 2 recusa qualquer outro destino). **Não** monte o keyring, `HOME`/`APPDATA` nem `docker.sock`.

O caminho real no Windows ainda não está fechado. Exemplo para descomentar em `docker-compose.forge.yml` e ajustar:

```yaml
# - "C:/Users/<USER>/Documents/ObsidianVault:/vault:ro"
# - "C:/Users/<USER>/Documents/ObsidianVault/Forge:/vault/Forge"
```

```powershell
$env:FORGE_OBSIDIAN_VAULT = '/vault'
$env:FORGE_OBSIDIAN_ALLOW = 'Forge,Projetos'
```

A API lista e lê `.md` só dentro da allowlist: `realpath`, sem seguir symlink para fora, com teto de tamanho e de quantidade. O log guarda caminho relativo e hash, nunca o texto. Escrita só em `Forge/` (notas de issues concluídas em `Forge/<repo>/<número>.md`): nome sanitizado, pastas intermediárias só sob `Forge/`, arquivo temporário + `replace`.

### Investigação: pedido automático e radar de prioridades

**Pedido automático.** Na Investigação, o pedido pode ser escrito ou vir de uma issue. Em "Usar uma issue", `POST /api/investigations/run` recebe `mode: "issue"` e `issue_key`. O backend lê título, corpo, labels e os 10 comentários mais recentes com `gh issue view` (somente leitura, só repositórios da allowlist), passa tudo pela redação de segredos, junta um pedido padrão de investigação e o complemento opcional de quem pediu. O repositório da issue entra na investigação automaticamente. `GET /api/investigations/issue-preview?issue=<repo>#<n>` devolve a prévia que a tela mostra antes de rodar. Erros: `issue_required`, `repo_not_allowed`, `issue_unavailable` (502), `gh_missing` (503).

**Radar de prioridades.** O botão "Radar de prioridades" abre um painel lateral com o último relatório do board Backlog de TI (projeto 13). O backend roda sozinho **uma vez por dia**, no horário configurado no próprio agente (**Agentes → Radar de prioridades → Configuração do agente**; padrão 13:00, fuso `FORGE_RADAR_TIMEZONE`). **A agenda vem desligada: o radar só roda sozinho depois que o owner ativa ali.** "Analisar agora" continua disponível. Se o servidor subir até 10 minutos depois do horário, ainda roda naquele dia. Editor ou owner pode disparar `POST /api/radar/run` (202; 409 se já houver uma rodada). Cada rodada:

1. lê os itens abertos do board com `gh api graphql` (somente leitura, sem mutação);
2. pontua por regra fixa em `src/forge_core/radar/scoring.py`: prioridade, segurança, tempo parado (`FORGE_RADAR_STALE_DAYS`, padrão 14), sprint e data alvo vencidas, reaberta, sem responsável;
3. separa em "Concluir agora" (até 5, exige sinal de urgência), "Paradas" (até 10) e "Vale investigar" (até 8: triagem longa, sem prioridade ou sem estimativa);
4. pede ao motor configurado um resumo curto do topo. Se as listas forem iguais às da última rodada com resumo, reaproveita o resumo e não chama o motor (custo zero). Se o motor falhar, o relatório sai sem resumo: a ordem não depende da IA;
5. grava em `radar_reports` (append-only, migração 0020) e registra uma execução do agente "Radar de prioridades" na aba Agentes.

O prompt do resumo leva só chave, título, campos do board e motivos, com segredos mascarados. Nada é escrito no GitHub. Leitura: `GET /api/radar`, `GET /api/radar/reports` (últimos 30) e `GET /api/radar/reports/{id}`. "Investigar" num item abre a investigação em modo issue; itens de repositórios fora da allowlist aparecem, mas sem esse botão.

### Motor, modelo e agenda (configurações de IA)

As configurações ficam em `app_settings` (migração 0022). Só o owner altera; editor consulta.

- **Agente "Radar de prioridades"** (aba Agentes → clicar no agente → *Configuração do agente*): agenda diária liga/desliga (desligada por padrão), horário (padrão 13:00), motor e modelo do resumo. `GET /api/agents/{id}` traz `config`; `POST /api/agents/{id}/config` grava. O agente é cadastrado na subida do servidor, então dá para configurar antes da primeira rodada. O gatilho e o motor exibidos no agente acompanham essa configuração.
- **Investigação** (card *Nova investigação* → botão *Motor: …*): motor e modelo. `GET/POST /api/ai-settings` (chave `investigation`).
- **Motores:** `Claude Code CLI` (assinatura; padrão) ou `API da Anthropic` (SDK oficial `anthropic`, cobrança por token na conta da API). Modelos: Claude Opus 5.5, Sonnet 5.5 e Haiku 5.5.

Pela CLI, cada chamada carrega o contexto do próprio Claude Code (cerca de 25 mil tokens de cache). Pela API vai só o pedido: no resumo do radar, algumas centenas a poucos milhares de tokens. Na API, o radar usa esforço `low` e teto de 2.048 tokens; a investigação, esforço `medium` e 16.000. Com Opus 5.5 ou Sonnet 5.5 a chamada liga o fallback do servidor (`fallbacks: "default"`), que refaz o pedido em outro modelo se o primeiro recusar.

**Configurar a chave da API:**

1. Em `console.anthropic.com`, crie uma chave em *API Keys* (e cadastre forma de pagamento ou créditos).
2. No arquivo `.env` do Forge (fora do Git), adicione `FORGE_ANTHROPIC_API_KEY=<SEGREDO>`.
3. Recrie só o backend: `docker compose -f docker-compose.forge.yml up -d forge_backend`.
4. A API passa a aparecer como "Configurada"; escolha "API da Anthropic" na configuração do agente do radar e/ou no motor da investigação.

A chave nunca aparece na tela, no log, no banco nem no Git. Para desligar, remova a linha do `.env` e recrie o backend; o uso que estiver em "API" passa a falhar com `anthropic_not_configured` até voltar para "Claude Code CLI".

### Agentes: detalhe e consumo do motor

Clicar num agente na aba Agentes abre o detalhe (`GET /api/agents/{id}`): situação, escopo, gatilho, motor, totais (execuções, taxa de sucesso, duração média, custo estimado total e dos últimos 30 dias), consumo de tokens por tipo e as 50 execuções mais recentes. Cada execução abre tokens de entrada, saída, cache lido e cache gravado, turnos, modelo e log.

O uso vem do JSON do `claude -p --output-format json` (`usage`, `modelUsage`, `total_cost_usd`) e fica em `agent_executions` (migração 0021). O custo é a **estimativa a preço de lista da API** que o próprio Claude Code calcula (`costBasis: "list"`); com assinatura não é cobrança por chamada, serve para comparar consumo. Execuções antigas, sem chamada ao motor ou com motor que não informa uso ficam como "—". Hoje só o radar de prioridades registra execuções com uso.

### Volume `forge_graphs` e poll de release

O backend instala `graphifyy==0.9.106` (comando `graphify`) e roda só `graphify extract <clone> --code-only` com `GRAPHIFY_BACKEND=none` (offline, sem chave, sem LLM). A saída (`graph.json` + metadados: tag, commit, data, nós/arestas) vai ao volume `forge_graphs` montado em `/graphs`.

Na subida e a cada `FORGE_GRAPH_POLL_SECONDS` (padrão 1 h), o backend consulta a tag de release mais recente de cada um dos 5 repositórios ativos da allowlist via `gh` da sessão já logada no volume `forge_cli_home`. **Não** há `GH_TOKEN` / `GITHUB_TOKEN` no compose nem nos logs. Se a tag mudou, reclona e reindexa. Sem release, cai no HEAD da branch padrão (`gh` GraphQL somente leitura: nome da branch + SHA); o poll reindexa quando o SHA muda. O extract usa `graphify extract <clone> --code-only --out <dir>` (cwd no clone) e copia `graph.json` para o volume. O `graph.json` real do Graphify é NetworkX `node_link_data` (`nodes` + `links`, metadados em `graph`, campos extra ignorados). «unchanged» só vale com `status=ok` na metadata, o mesmo ref/SHA e um `graph.json` válido com mais de 0 nós; falha anterior, ficheiro em falta/inválido ou metadata sem sucesso volta a indexar. Se falhar, o log traz o motivo curto (`missing_output`, `invalid_json`, `schema:missing_nodes`, `too_large`, `exit_code=N`, `timeout seconds=N`) sem conteúdo, sem caminho fora do volume e sem segredo. Um lock impede duas corridas juntas: o segundo **Atualizar grafo** devolve 200 com o progresso (`queued`/`running`/`done`/`error`) em `GET /api/graphs/status`, a UI mostra «Indexando…» e desliga o botão. O papel **owner** dispara `POST /api/graphs/refresh` (CSRF + `audit_log`). Editor ou owner lê o status e a Teia. O front não fala com o Graphify nem com o disco.

O mesmo poll também importa issues **fechadas** e as que estão na coluna Done do board IT Backlog (projeto 13), só dos 5 repositórios da allowlist. A leitura é `gh` na sessão já logada: `issue list/view`, `pr view` e GraphQL. **Não** cria nem edita issue, PR ou item do board. O corpo passa por redação (tokens `ghp_`/`gho_`/`github_pat_`, chaves AWS, JWT, `password=`/`senha:`/`token=`, connection string com credencial, chave privada) **antes** de gravar. Upsert em Postgres por `repo+number` (reimportar atualiza). Sem vault, o registro vive só no banco. Com `FORGE_OBSIDIAN_VAULT` e pasta `Forge/` gravável, cada issue vira `Forge/<repo>/<número>.md` (helper atômico, `realpath`, sem symlink). O papel **owner** tem o botão **Importar issues concluídas** na Investigação (`POST /api/completed-issues/import`, CSRF + `audit_log` com contagens, sem corpo). Editor ou owner lê semelhantes em `GET /api/completed-issues?issue=owner/repo#n`. O rascunho de tarefa cita as top 5 no markdown e no prompt do modelo; notas do vault **não** entram no prompt.

### Riscos e mitigações

| Risco | Mitigação |
| --- | --- |
| Ler pastas do vault além da allowlist | `FORGE_OBSIDIAN_ALLOW` + `realpath` + recusa de symlink; sem allowlist a API fica desligada |
| Escrita fora de `Forge/` | overlay RW só nessa pasta; helper recusa nome com barra/`..` e grava atômico |
| Vazamento do corpo da nota | `audit_log` e logs só com id/tamanho ou path/hash; UI com `textContent` |
| Graphify chamar LLM ou rede | `GRAPHIFY_BACKEND=none` + `--code-only`; testes dublê de `gh`/`graphify`/rede |
| Token GitHub no ambiente | `gh` usa a sessão do volume; `GH_TOKEN`/`GITHUB_TOKEN` fora do compose e do filtro de env |
| Segredo no corpo da issue importada | redação antes de gravar/usar; `audit_log` e logs só com repo/número/bytes/hash |
| Importador escrever no GitHub | só comandos de leitura (`issue list/view`, `pr view`, GraphQL query); testes recusam create/edit |
| Volume de grafo no rootfs read-only | named volume `forge_graphs` em `/graphs` (uid 1000 na imagem) |
| Montar demais do host | proibido keyring, `HOME`/`APPDATA`, `docker.sock` |

## Área Conexões (`/conexoes`)

Cadastro de MySQL, Postgres, FTP, SFTP e Portainer, com vários hosts por conexão (rótulo + ordem; um host preferido). Só o papel **owner** cria, edita ou apaga. **Editor** (ou owner) lista e testa. O teste tenta o host preferido e depois os demais, ~5 s cada, e diz qual funcionou ou por que cada um falhou. O front só chama `/api/connections*`; o segredo nunca volta na API (`secret_set: true/false`) e a tela só permite substituí-lo.

### Gerar a chave

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Bash: o mesmo comando. Guarde o valor fora do Git. Nome da variável: **`FORGE_CONNECTIONS_KEY`**. No container o entrypoint grava `/run/secrets/forge_connections_key` (0600 no tmpfs) e **remove a variável do processo**. O backend lê só `FORGE_SECRET_CONNECTIONS_KEY_FILE` (caminho), nunca um arquivo de config do repositório. Sem chave, a área informa que está desligada; o resto do painel continua no ar.

No compose, a chave é opcional (`${FORGE_CONNECTIONS_KEY:-}`). Defina-a no ambiente **antes** do `up`, como as senhas do Postgres. O `forge_backend` continua `read_only` + tmpfs `/run/secrets` (plano B); não use `secrets.file` nem monte o keyring/`HOME`/`docker.sock`.

### Rotação

1. Gere uma chave nova (comando acima).
2. Recadastre o segredo de **cada** conexão na tela (a chave antiga não descriptografa o ciphertext anterior).
3. Exporte `FORGE_CONNECTIONS_KEY` com o valor novo e recrie o `forge_backend` (`up -d --force-recreate forge_backend`). A senha do Postgres no volume **não** muda com isso.
4. Não deixe a chave antiga nem a nova em arquivo versionado, log ou dump publicado.

O ciphertext em `connections.secret_ciphertext` é Fernet. `forge_readonly` pode SELECT nessa coluna (é cifrada); não vê o valor em claro. A API e o `audit_log` não gravam o segredo.

## HeidiSQL e DBeaver (somente leitura)

Use **sempre** `forge_readonly`. Não use `forge_owner` no cliente SQL (é o migrador/superuser desta instância local).

| Campo | Valor |
| --- | --- |
| Host | `127.0.0.1` |
| Port | `5433` (ou o valor de `FORGE_PG_HOST_PORT`) |
| Database | `forge` |
| User | `forge_readonly` |
| Password | a mesma que você pôs em `FORGE_PG_READONLY_PASSWORD` (não está neste runbook) |
| SSL | desligado no loopback local |

Este papel tem SELECT nas tabelas, **exceto** `sessions.token_hash`. Sem INSERT/UPDATE/DELETE/DDL.

Rascunhos e vínculos depois de criar uma tarefa:

```sql
SELECT id, task_id, repo, status, preview_hash, created_at FROM drafts ORDER BY created_at;
SELECT id, task_id, kind, repo, number, url, board_item_id, created_at FROM task_links ORDER BY created_at;
SELECT repo, number, title, closed_at, url, imported_at FROM completed_issues ORDER BY repo, number;
```

## Backup

```powershell
docker compose -f docker-compose.forge.yml exec forge_postgres pg_dump -U forge_owner -d forge -Fc -f /tmp/forge.dump
docker compose -f docker-compose.forge.yml cp forge_postgres:/tmp/forge.dump .\forge.dump
```

Guarde o dump fora do Git. Restaure só em ambiente de teste.

## Troubleshooting

| Sintoma | O que fazer |
| --- | --- |
| `Bind for 0.0.0.0:5433 failed` / porta em uso | Outro Postgres (compose de dev). `down` nele ou `FORGE_PG_HOST_PORT` |
| `forge-init: segredo ausente/vazio` | Defina as três senhas no ambiente **antes** do primeiro `up` (volume novo) |
| `forge-web: segredo ausente` | O entrypoint não materializou `/run/secrets` a partir da env; conferir tmpfs `/run/secrets` e as variáveis `FORGE_PG_*_PASSWORD` |
| Conexões desligada / `vault_disabled` | Falta `FORGE_CONNECTIONS_KEY` no ambiente do compose; gerar Fernet (comando acima), exportar e recriar o `forge_backend` |
| Teia / vault Obsidian desligado | Falta `FORGE_OBSIDIAN_VAULT` ou `FORGE_OBSIDIAN_ALLOW`, ou o bind mount não está em `/vault`. A Teia segue com issues, PRs, notas e código |
| Grafo `not_indexed` / extract falhou | Ainda não houve extract, ou o `graph.json` foi recusado (`missing_output` / `too_large` / `schema`). Owner: **Atualizar grafo**. Repo sem release usa o HEAD da branch padrão. Confira `gh auth status` no container |
| Teia mostra «Indexando…» | Já há um extract em curso; o botão fica desligado e `GET /api/graphs/status` lista o progresso por repo |
| Investigação sem issues concluídas | Owner: **Importar issues concluídas** (ou esperar o poll). Confira `gh auth status` no container. Sem vault, o registro fica só no Postgres |
| `vault_invalid` | A chave não é Fernet (32 bytes em Base64 URL). Gere outra e recadastre os segredos das conexões |
| `forbidden` em salvar conexão | Falta papel `owner`. Listar/testar exige `editor` ou `owner` |
| `forge-auth: FORGE_DATABASE_URL é obrigatória` | Comando rodou **fora** do container. Dentro, os arquivos de segredo preenchem a URL |
| `host_rejected` | Host fora da allowlist. Se mudou `FORGE_FRONTEND_HOST_PORT`, o compose já interpola em `FORGE_WEB_HOSTS`; se você definiu `FORGE_WEB_HOSTS` à mão, inclua a porta nova |
| `csrf` | Recarregue a página e tente de novo (cookie `forge_csrf` + cabeçalho `X-CSRF-Token`) |
| `forbidden` ao gerar/confirmar | Falta papel `editor` (owner sozinho não basta) |
| `diff_changed` | A pré-visualização mudou; salve o rascunho e confirme de novo |
| `pending_fields` | Ainda há `[PENDENTE]` nas seções listadas no JSON `fields`; edite o corpo ou complemente o contexto |
| `project_scope` | `gh auth login -s project` ou `gh auth refresh -s project` dentro do container |
| `cannot create secret ... file is the sole supported option` | Compose recusou `secrets.environment` em serviço `read_only`. Este repositório usa o plano B (tmpfs `/run/secrets` + entrypoint); atualize a imagem e `up` de novo |
| `exec /entrypoint.sh: no such file or directory` / initdb sem papéis | Scripts com CRLF (`core.autocrlf=true`). `git add --renormalize .` ou reclonar; `.gitattributes` força LF em `*.sh`, `*.conf` e `Dockerfile*` |
| Selects de tipo/prioridade/size vazios | `/api/board/fields` falhou; a tela mostra o erro (quase sempre escopo `project` do gh) |
| `device_flow_disabled` | Habilite Device Flow no OAuth App |
| Página em 8091 recusada / conexão recusada | A 8091 do backend **não** é publicada. Use `http://127.0.0.1:8090` |
| `gh` / `cursor-agent` sem permissão em `/home/forge` | Volume antigo como root: `chown` uma vez como uid 0 (passo acima) |
| Volume antigo, senha nova ignorada | A senha do papel já está no PGDATA; `ALTER ROLE` |

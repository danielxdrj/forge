# Plano: área de chamados (TI e Desenvolvimento)

Estado: **aprovado em 12/12/2026**, com as decisões abaixo. Implementado até agora, no mesmo PR
destes planos:
- o padrão de abas por setor (decisão 7);
- TI abre chamado para qualquer outro setor, como o Desenvolvimento já fazia (`OPEN_TO_ALL` em
  `tickets/service.py`). O setor que recebe muda a situação;
- **Forge** entra na lista de sistemas dos chamados para o Desenvolvimento; a issue nasce em
  `danielxdrj/forge` (`SYSTEMS` passa a guardar dono/nome do repositório);
- o destino fica explícito na tela de chamados. O formulário mostra cada destino como opção, com uma
  linha do que aquele setor resolve; quando há um destino só, o botão e a seção de enviados dizem
  qual é ("Abrir chamado para o Desenvolvimento"). "O que deu ruim" só aparece para TI e
  Desenvolvimento. Antes, o TI via um campo cinza bloqueado e parecia abrir chamado para ele mesmo;
- **PR C0 (feito):** setor Cobrança (`cobranca`) nos CHECKs (migration `0027_cobranca_job_role`),
  no catálogo e na navegação; função da conta (`job_role` em `account_states`: gerente, subgerente ou
  colaborador; conta antiga vale colaborador), escolhida em Usuários; na Cobrança, só gerente e
  subgerente abrem chamado (`LEAD_ONLY` em `tickets/service.py`, 403 `lead_only`), e o resto do setor
  acompanha; trocar a função derruba a sessão. Jurídico fora de uso (`INACTIVE_SECTORS`): sem conta
  nova, fora da navegação, da orquestração e dos destinos; os dados antigos ficam no banco.

Base: `main` em `bb817ed`.

## Decisões de 12/12/2026

Do responsável:

1. **Setores em uso agora:** Financeiro, Cobrança e TI, além do Desenvolvimento. Jurídico e os demais
   ficam fora por enquanto: sem contas, fora da navegação e fora da lista de destinos.
2. **Quem abre:** Financeiro, qualquer pessoa; **Cobrança, só gerente e subgerente**; TI, qualquer
   pessoa, **para qualquer outro setor** (controla as pendências do TI com cada setor, como Cobrança
   e Financeiro, e pede ao Desenvolvimento, inclusive mudanças no Forge); Desenvolvimento, qualquer
   pessoa, para qualquer outro setor.
3. **Quem responde:** no Desenvolvimento, qualquer dev; no TI, qualquer pessoa do TI.
4. **Colegas do setor veem e comentam** os chamados do setor.
5. **Prioridade em duas partes:** quem pede escolhe a urgência dele (prioridade pedida); o setor que
   atende decide a prioridade de resolução (urgente, alta, normal, baixa). Uma não apaga a outra.
6. O restante fica com as apostas deste plano (seção 11 lista o que virou decisão).
7. **Abas por setor:** todo setor começa só com **Chamados**. O master libera ou retira as outras
   em Configurações › Orquestração de setores. Feito no mesmo PR destes planos
   (`sectors/access.py`, `DEFAULT_TABS`).

Como "gerente e subgerente" vira regra: cada conta ganha uma **função** (`gerente`, `subgerente`,
`colaborador`), escolhida pelo master na tela de Usuários. Uma regra por setor em código diz quem
abre: Cobrança exige gerente ou subgerente; os outros setores aceitam qualquer função. Assim um
setor novo com a mesma regra não exige papel novo.
Skills usadas: `briefing-site` (variante "tela de sistema") e `design-sem-cara-de-ia`.
Visual: segue a direção de [`plano-redesenho-frontend.md`](plano-redesenho-frontend.md).
Responde à decisão pendente **D-14** do [plano mestre](../PLANO_MESTRE.md) (aviso, prazo e relatório
dos chamados), se aprovado.

---

## 1. O que já existe e será reaproveitado

O Forge já tem a primeira versão dos chamados (PR #47 e #48). Este plano **evolui** o que existe;
não cria um módulo novo.

| Peça | Onde | O que faz hoje |
| --- | --- | --- |
| Contas, nível e setor | `auth/local.py`, `web/accounts.py`, migration `0024` (`local_accounts`, `account_states`) | Login por e-mail e senha; nível master ou usuário; um setor por pessoa |
| Quem vê o quê | `sectors/access.py` (`Viewer`, `require_tab`), `sector_area_access` | Aba Chamados liberada por setor; master e devs veem tudo |
| Chamados | `tickets/service.py`, `web/tickets.py`, migrations `0025` e `0026` | Abrir, listar enviados e recebidos, mudar situação, "Criar issue" |
| Situações | `tickets.status` | `aberto`, `em_andamento`, `resolvido`, `sem_acao`, `nao_era_problema` |
| Para quem | `targets_for` | Setores abrem para TI e Dev; TI abre para Dev; Dev abre para qualquer setor; master abre em nome de outro setor |
| Sistema e item | `SYSTEMS`, `_items_for` | Para o Dev, escolher FEB, COB ou Gestão; "o que deu ruim" = automação do setor ou "Outro" |
| Issue | `create_issue` | Só no clique do dev; cria no repositório do sistema e põe no Project 13 |
| Auditoria | `tx.audit` em `audit_log` | `ticket.create`, `ticket.status`, `ticket.issue` |
| Redação | `logging.redact` | Título e descrição passam por redação antes de gravar |
| Tela | `setores.js:339-615` | Contadores, tabela de recebidos e enviados, detalhe dentro da linha, modal "Abrir chamado" |
| Agente planejado | `areas/catalog.py:203` | "Triagem de chamados" (TI, Haiku, não escreve, fase 5) |

**O que falta:** conversa (comentários), histórico visível, categoria, prioridade, responsável,
"aguardando solicitante", confirmação de quem pediu, prazo, avisos, anexos e relatórios. Quem pede
hoje vê "Sem descrição." e mais nada ([captura 14](capturas-2026-12-12/14-juridico-chamado-aberto.jpg)).

---

## 2. Brief (tela de sistema)

| Campo | Conteúdo |
| --- | --- |
| Tipo | Tela de sistema: abrir chamado, minha fila, painel do atendente, detalhe com histórico |
| Negócio e público | Setores da F&B em uso (Financeiro, Cobrança e TI) pedem ajuda ao TI e ao Desenvolvimento. Quem pede é novato no Forge e usa pouco; quem atende é experiente e usa o dia inteiro. |
| Ação única | Quem pede: **Abrir chamado**. Quem atende: **pegar o próximo chamado e responder**. |
| Caminho | Pede → recebe número → acompanha em "Meus chamados" → responde se pedirem → confirma que resolveu. Atende → vê a fila ordenada por prazo → assume → conversa → resolve ou cria issue. |
| Fica de fora | Chat em tempo real, base de conhecimento, portal para cliente externo, IA na triagem (fica para o agente planejado, fase 5), inventário de equipamentos, WhatsApp, pesquisa de satisfação com nota, chamados entre setores que não sejam TI ou Dev como destino padrão (o Dev ainda abre para qualquer setor, como hoje). |
| Convicção final | "Meu pedido chegou, alguém está cuidando, e eu sei quando vai ficar pronto." |
| Tarefa principal | Quem pede: descrever o problema em menos de 1 minuto. Quem atende: decidir o próximo passo de um chamado sem trocar de tela. |
| Frequência e densidade | Quem pede: 1 a 4 vezes por mês **(aposta)**; tela calma, 1 coluna. Quem atende: o dia inteiro; tela densa, fila de 20+ linhas sem rolar em 1440 px, prazo e "aguardando você" nunca escondidos. |
| Materiais reais | Código e tabelas da seção 1; lista de sistemas (FEB, COB, Gestão); catálogo de agentes do TI. |
| O que falta | [TROCAR: categorias reais do TI e do Dev]. [TROCAR: prazos por prioridade]. [TROCAR: horário de atendimento e feriados]. [TROCAR: quem atende no TI e no Dev (nomes para atribuição)]. |
| Referências | Nenhuma enviada. |
| Restrições | AGENTS.md: nada escrito no GitHub sem o clique "Criar issue"; texto livre passa por `redact`; nenhum segredo em chamado ou anexo. LGPD: anexos podem conter dado de cliente ou processo (política D-07). Tabelas de histórico append-only, como as de auth (ADR-014). WCAG AA. |

---

## 3. Papéis e permissões

Os papéis **não** criam nível novo de conta. Saem do que já existe: nível (master/usuário) + setor +
"é o setor de destino" (`_can_handle`).

| Papel | Quem é | Como o Forge sabe |
| --- | --- | --- |
| Solicitante | Pessoa logada que pode abrir pelo próprio setor: Financeiro, TI e Dev, qualquer um; Cobrança, só gerente e subgerente | `viewer.sector` = `origin_sector` + regra de função do setor |
| Colega do setor | Outra pessoa do mesmo setor de quem abriu | mesmo `origin_sector` |
| Atendente | Pessoa do setor de destino (TI para `ti`; dev para `desenvolvimento`) | `_can_handle` |
| Master | Desenvolvimento, nível master | `viewer.master` |

| Ação | Solicitante | Colega do setor | Atendente | Master |
| --- | --- | --- | --- | --- |
| Abrir chamado | sim | só se a função permitir (Cobrança) | sim (para o outro destino) | sim, também em nome de outro setor |
| Ver chamados do próprio setor | sim | sim (decidido) | — | sim |
| Ver a fila do destino | não | não | sim | sim |
| Comentar (público) | sim | sim | sim | sim |
| Nota interna (só atendentes veem) | não | não | sim | sim |
| Anexar | sim | sim | sim | sim |
| Assumir / atribuir | não | não | assumir para si; atribuir a colega do destino | sim |
| Prioridade pedida | escolhe ao abrir | não | não muda | sim |
| Prioridade de resolução e categoria | não | não | sim | sim |
| Mudar situação | só "confirmar resolvido" e "reabrir" | não | sim | sim |
| Criar issue (destino Dev) | não | não | sim (dev) | sim |
| Ver relatórios | não | não | do próprio destino | todos |
| Configurar categorias e prazos | não | não | não | sim |

Tudo passa pelo servidor (`require_tab` + checagem no serviço). A tela não é barreira.

---

## 4. Fluxo de situações

```
               ┌──────────────── reabrir (até 7 dias) ───────────────┐
               ▼                                                     │
  Novo ──► Em triagem ──► Em atendimento ──► Resolvido ──► Fechado ◄─┘
   │           │         (Dev: "Em desenvolvimento")  ▲         ▲
   │           │              │      ▲                │         │ solicitante confirma
   │           │              ▼      │ responde       │         │ ou 5 dias úteis sem resposta
   │           │      Aguardando solicitante ─────────┘
   │           │
   └───────────┴──► Encerrado: sem ação · não era problema · duplicado
```

| Situação | Valor gravado | Quem move para cá | Prazo corre? |
| --- | --- | --- | --- |
| Novo | `aberto` (mantido) | sistema, ao abrir | resposta: sim |
| Em triagem | `triagem` (novo) | atendente, ao assumir | resposta: para ao primeiro comentário público |
| Em atendimento / em desenvolvimento | `em_andamento` (mantido; rótulo muda pelo destino) | atendente; "Criar issue" também move | resolução: sim |
| Aguardando solicitante | `aguardando_solicitante` (novo) | atendente, ao perguntar algo | **pausado** |
| Resolvido | `resolvido` (mantido) | atendente | parado |
| Fechado | `fechado` (novo) | solicitante confirma; ou automático depois de 5 dias úteis **(aposta)** | — |
| Encerrado | `sem_acao`, `nao_era_problema` (mantidos), `duplicado` (novo, aponta o original) | atendente | — |

Regras:
- Comentário público do solicitante num chamado "Aguardando solicitante" volta-o para
  "Em atendimento" sozinho (regra, sem IA).
- Reabrir só a partir de Resolvido ou Fechado, até 7 dias depois **(aposta)**; depois disso, abre-se
  um chamado novo ligado ao antigo.
- Toda mudança vira um evento no histórico com quem, quando, de onde e para onde.
- Os valores atuais continuam válidos: nenhum chamado existente muda de situação na migração.

---

## 5. Categorias, prioridade e prazo

**Categorias** ficam num catálogo versionado em código, `tickets/catalog.py`, como `SYSTEMS` e
`areas/catalog.py` **(aposta)**. Mudar a lista é um PR pequeno; sem tela de edição na primeira versão.

| Destino | Categorias propostas [TROCAR pelas reais] |
| --- | --- |
| TI | Acesso e senha · Computador e periféricos · Impressora · Rede e internet · E-mail · Programa ou licença · Outro |
| Desenvolvimento | Erro no sistema · Melhoria · Relatório ou dado · Acesso ao sistema · Automação do Forge · Outro |
| Outros setores (pedido do TI ou do Dev) | Pendência · Devolução de equipamento · Informação · Outro |

O "Sistema" (FEB, COB, Gestão ou Forge) continua obrigatório quando o destino é Dev. O "O que deu ruim"
(automação do setor) vira a categoria "Automação do Forge" + o item.

**Prioridade (decidido em 12/12/2026).** São duas, e as duas aparecem no chamado:

| Campo | Quem escolhe | Valores | Para que serve |
| --- | --- | --- | --- |
| Prioridade pedida | quem abre | Urgente · Alta · Normal · Baixa, cada uma com uma linha de ajuda ("Urgente: parei, não consigo trabalhar") | Diz a urgência de quem pede; ordena a fila enquanto ninguém decidiu |
| Prioridade de resolução | o setor que atende (Dev ou TI) | Urgente · Alta · Normal · Baixa | Decide o prazo de resolução e a ordem de trabalho |

Enquanto a prioridade de resolução não é definida, ela fica vazia e a fila mostra "a definir". A
prioridade pedida nunca é sobrescrita; a de resolução muda quantas vezes for preciso, sempre com
evento no histórico.

**Prazo (SLA)**, calculado por regra, em horário útil, nunca por IA. A 1ª resposta segue a
prioridade pedida (ninguém decidiu ainda); a resolução segue a prioridade de resolução, a partir do
momento em que ela é definida. Os valores abaixo são o padrão inicial, editável pelo master em
Configurações › Chamados:

| Prioridade | 1ª resposta | Resolução |
| --- | --- | --- |
| Urgente | [TROCAR: 1 h útil] | [TROCAR: 1 dia útil] |
| Alta | [TROCAR: 4 h úteis] | [TROCAR: 3 dias úteis] |
| Normal | [TROCAR: 1 dia útil] | [TROCAR: 5 dias úteis] |
| Baixa | [TROCAR: 2 dias úteis] | [TROCAR: 10 dias úteis] |

Horário útil: [TROCAR: seg a sex, 8h–18h, America/Sao_Paulo] e lista de feriados [TROCAR].
Para o Dev, o prazo de resolução vale até "Criar issue" **(aposta)**; depois disso o chamado mostra o
estado da issue, e o prazo do desenvolvimento segue o backlog (Project 13).

---

## 6. Comentários, anexos e avisos

**Comentários.** Conversa em ordem cronológica, como eventos do histórico. Dois tipos: público
(todos do chamado veem) e nota interna (só atendentes e master). Texto passa por `redact` antes de
gravar. Sem edição; correção é um comentário novo (append-only) **(aposta)**.

**Anexos** (depende da pergunta 7):
- Uso principal: print da tela de erro e PDF. Tipos: PNG, JPG, PDF, TXT, LOG. Até 10 MB por arquivo,
  5 por comentário **(aposta)**.
- Colar print com Ctrl+V no campo de comentário.
- Guardados fora do banco, num volume próprio (`forge_attachments`), com nome aleatório e hash;
  baixados só por rota autenticada que checa a permissão do chamado.
- Imagem não passa por `redact`. Aviso fixo no campo: "Não anexe senha, token nem documento de
  cliente sem necessidade."
- Retenção: [TROCAR: prazo] (D-07).

**Avisos**, por regra, sem IA:

| Evento | Quem recebe | Na primeira versão | Depois (D-04) |
| --- | --- | --- | --- |
| Chamado novo | Atendentes do destino | contador na sidebar | e-mail |
| Comentário público | Quem abriu + responsável | marcador "novo" na lista | e-mail |
| Aguardando solicitante | Quem abriu | topo de "Meus chamados", contador | e-mail |
| Resolvido | Quem abriu | topo de "Meus chamados" | e-mail com "Confirmar" |
| Prazo a 80% / estourado | Responsável e master | cor de atenção na fila | e-mail |

"Novo" e contador vêm de uma tabela de leitura por pessoa (`ticket_reads`), comparando com o último
evento do chamado.

---

## 7. Modelo de dados

Migration nova **`0028_tickets_flow`** (a `0027` fica com o setor Cobrança e a função da conta, PR C0) (SQLite e Postgres). No SQLite, `tickets` é recriada com as
mesmas colunas da 0026 + as novas, como a 0026 fez; nenhuma migration já aplicada é editada.

**`tickets`** (mutável, como hoje) ganha:

| Coluna | Tipo | Observação |
| --- | --- | --- |
| `status` | CHECK ampliado | + `triagem`, `aguardando_solicitante`, `fechado`, `duplicado` |
| `category` | TEXT, default `''` | id do catálogo; `''` nos chamados antigos |
| `requested_priority` | TEXT, CHECK (`baixa`, `normal`, `alta`, `urgente`), default `normal` | escolhida por quem pede; nunca sobrescrita |
| `priority` | TEXT, CHECK (`''`, `baixa`, `normal`, `alta`, `urgente`), default `''` | prioridade de resolução; o setor que atende decide; `''` = a definir |
| `assignee_id` | TEXT, default `''` | `identities.id` do responsável |
| `due_response_at`, `due_resolution_at` | TEXT | calculados ao abrir e ao mudar prioridade |
| `first_response_at`, `resolved_at`, `closed_at` | TEXT, default `''` | para relatório e prazo |
| `paused_seconds` | INTEGER, default 0 | tempo em "aguardando solicitante" |
| `duplicate_of` | INTEGER, nulo | id do chamado original |
| `last_event_id` | INTEGER | para "novo" e ordenação |

**`ticket_events`** (append-only: o papel da aplicação só tem INSERT e SELECT):

| Coluna | Observação |
| --- | --- |
| `id` | PK |
| `ticket_id` | FK `tickets` |
| `kind` | `created`, `status`, `comment`, `note`, `assign`, `priority`, `category`, `issue`, `attachment`, `reopen`, `sla_breach` |
| `from_value`, `to_value` | para mudanças |
| `body` | texto redigido (comentário ou nota) |
| `internal` | 0/1: nota interna |
| `actor_id`, `actor_label` | quem fez; label guardado para sobreviver a conta desativada |
| `at` | ISO UTC |

Na migração, cada chamado existente ganha um evento `created` com a data original.

**`ticket_attachments`**: `id`, `ticket_id`, `event_id`, `filename` (redigido), `mime`, `size`,
`sha256`, `storage_key`, `uploaded_by`, `at`. Remoção lógica por evento, não por DELETE.

**`ticket_reads`**: `identity_id` + `ticket_id` (PK), `last_event_id`, `at`. Mutável.

**`ticket_sla_policies`**: `target`, `priority` (PK composta), `response_minutes`,
`resolution_minutes`, `updated_by`, `updated_at`. Mais `business_calendar` (horário e feriados) em
`app_settings` (migration `0022`) **(aposta)**.

O `audit_log` continua recebendo `ticket.*` para segurança; `ticket_events` é o histórico de negócio
que a tela mostra.

---

## 8. Telas

Todas dentro da aba **Chamados** de cada área (`#<area>/chamados`), com sub-rotas novas:
`#<area>/chamados/novo`, `#<area>/chamados/<id>`. Componentes do redesenho: linha de fila,
painel de detalhe, `statusTag`.

Os nomes, números e datas dos esboços abaixo são fictícios, só para mostrar o layout.

### 8.1 Abrir chamado (`#<area>/chamados/novo`)

Página, não modal: quem pede é novato e o formulário cresce com anexos.

```
Abrir chamado                                       (em nome de: Cobrança ▾  só master)

Para quem     ( ) TI — computador, acesso, impressora, rede
              ( ) Desenvolvimento — erro ou melhoria nos sistemas
Sistema       FEB · COB · Gestão                                  (só se Desenvolvimento)
Assunto       [categoria ▾]
Título        [ uma linha: o que parou                        ]
O que aconteceu [ o que você fez, o que esperava, o que apareceu ]
Prioridade    ( ) Urgente: parei  ( ) Alta: atrapalha muito  ( ) Normal  ( ) Baixa: dá para esperar
Anexos        [ arraste ou cole um print ]
                                                     [ Enviar chamado ]
Parecidos em aberto: #12 Impressora do 2º andar…  (regra: mesmo destino + categoria, últimos 7 dias)
```

- Destino explicado em uma linha de exemplos, em vez de "TI" e "Desenvolvimento" secos.
- "Parecidos em aberto" evita duplicado sem IA (mesma categoria e palavras do título).
- No celular: 1 coluna, campos em 16 px, botão "Enviar chamado" fixo embaixo.
- Depois de enviar: página do chamado com "Chamado #34 enviado. O TI responde até
  [prazo calculado]." (prazo real da política, nunca inventado).

### 8.2 Meus chamados (quem pede)

Tela padrão da aba Chamados para quem é de setor.

```
Chamados · Cobrança                                              [ Abrir chamado ]
1 aguardando você · 2 em andamento · 3 resolvidos este mês

Aguardando você
  #31  Campo de comarca não salva      Desenvolvimento   "Pode mandar um print?"  há 2 h  ●
Em andamento
  #28  Pedido de acesso à pasta        TI · Ana          responde até amanhã 12h
Resolvidos (confirme)
  #22  Relatório não exporta           Desenvolvimento   [ Confirmar ]  [ Reabrir ]
Fechados ▸ (recolhido)
```

- Agrupado pelo que a pessoa precisa fazer, não por situação técnica.
- Mostra quem está cuidando e até quando, quando houver.
- Filtro "Só os meus / Todo o setor" **(aposta: padrão "Todo o setor")**.

### 8.3 Painel do TI (e fila do Dev, mesma tela)

Para atendentes. Densa, ordenada por prazo.

```
Chamados · TI                                                     [ Abrir chamado ]
3 novos · 2 meus · 1 aguardando solicitante · 1 prazo estourado      [Busca      ]
Filtros: Responsável [Todos▾]  Categoria [▾]  Setor [▾]  Prioridade de resolução [▾]

 #   Título                          Setor        Categoria   Pedida/Resol.  Resp.  Prazo       Situação
 34  Impressora do 2º andar…         Financeiro   Impressora  Alta/—         —      2 h         Novo
 33  Acesso à pasta de modelos       Cobrança     Acesso      Alta/Normal    Ana    amanhã 12h  Em atendimento
 ...
                                         │ painel de detalhe do chamado selecionado (8.4) │
```

- Lista à esquerda, detalhe à direita em ≥ 1100 px; no celular, a linha abre a página do chamado.
- Prazo é a coluna de destaque: âmbar a 80%, vinho quando estourou, sempre com texto ("estourado há
  1 h"), nunca só cor.
- "Assumir" em um clique na linha. Atalhos de teclado: `j`/`k` navegam, `a` assume, `r` responde
  (decidido).
- Para o Dev, coluna "Sistema" no lugar de "Categoria" e o botão "Criar issue" no detalhe.
- Aba "Relatórios" dentro da tela (8.5), só para atendentes e master.

### 8.4 Detalhe com histórico (`#<area>/chamados/<id>`)

```
#33 Pedido de acesso à pasta de modelos                     Em atendimento ▾
Cobrança · aberto por Maria em 10/12 23:43 · Acesso
Pedida: Alta · Resolução: Normal [mudar] · Responsável: Ana [trocar]
Prazo: responde até 11/12 12h (cumprido) · resolve até 13/12 18h

  10/12 23:43  Maria abriu o chamado
               "Pessoa nova no setor, precisa da pasta de modelos."   [print.png]
  11/12 08:10  Ana assumiu · Novo → Em triagem
  11/12 08:12  Ana: "Qual o nome da pessoa e o e-mail dela?"
               Em triagem → Aguardando solicitante
  11/12 09:40  Maria: "João, joao@…"                    → Em atendimento
  11/12 09:41  Nota interna (Ana): "Liberar no grupo X do AD."

[ Responder… ] [Público | Nota interna]  [anexar]          [ Enviar ]
Ações: Aguardar solicitante · Resolver · Encerrar ▾ · Criar issue (Dev)
```

- Histórico único: abertura, conversa, mudanças e issue criada, em ordem.
- Notas internas com fundo diferente e o rótulo "Nota interna"; nunca aparecem para quem pede.
- Quem pede vê o mesmo histórico sem as notas internas e com só duas ações: responder e,
  quando resolvido, "Confirmar" ou "Reabrir".
- Ação destrutiva ("Encerrar") fica num menu, com motivo obrigatório.

### 8.5 Relatórios

Consultas por regra, sem IA; exportação CSV.

| Relatório | Para quê |
| --- | --- |
| Chamados por mês, por setor de origem e por categoria | Onde está a demanda |
| Tempo médio e mediano de 1ª resposta e de resolução, por prioridade | Se o prazo é realista |
| % dentro do prazo, por mês | Compromisso com os setores |
| Abertos por idade (0–2, 3–7, 8–30, 30+ dias) | O que está esquecido |
| Reabertos e duplicados | Qualidade do atendimento e do formulário |
| Chamados do Dev que viraram issue, por sistema | Liga a fila ao backlog |

O agente planejado "Caçador de repetição" (Dev) e o "Triagem de chamados" (TI) passam a ter os
dados de que precisam.

---

## 9. Pontos de integração

| Com | Como |
| --- | --- |
| Contas e setores (`auth/local.py`, `sectors/access.py`) | `Viewer` decide papel; nome de quem abriu/atende vem de `local_accounts.name`; lista de atendentes = contas ativas do setor de destino |
| Orquestração de setores | A aba `chamados` continua ligada/desligada por setor em `sector_area_access` |
| GitHub (`draft/github_gh.py`, Project 13) | "Criar issue" igual a hoje; o corpo da issue passa a incluir categoria, as duas prioridades e os comentários públicos redigidos; o evento `issue` entra no histórico. **Nenhuma escrita sem o clique.** |
| Tarefas (Dev) | A issue criada pelo chamado já aparece em Tarefas; o detalhe da tarefa mostra "veio do chamado #N" (link de volta) |
| Investigação | Botão "Investigar" no detalhe do chamado do Dev: abre uma investigação com título e descrição preenchidos (somente leitura, como hoje) |
| Redação (`logging.redact`) | Título, descrição, comentários e nome de anexo |
| Auditoria (`audit_log`) | Continua com `ticket.*`; acrescenta `ticket.comment`, `ticket.assign`, `ticket.attachment` |
| Catálogo de agentes | "Triagem de chamados" (fase 5) vai sugerir categoria e prioridade lendo `ticket_events`; quem decide é a pessoa |
| Configurações | Nova seção "Chamados" para o master: prazos por prioridade e calendário útil |
| Forge Bot (fase 4) | Responde "como abro um chamado" pela camada 1 (sem IA) |
| E-mail (D-04) | Avisos da seção 6 por e-mail, quando o provedor for decidido |
| Cobrança (setor novo) | Entra no PR C0 como setor de origem: CHECKs, catálogo, navegação e a regra de função (gerente e subgerente abrem) |
| Setores fora de uso | Jurídico sai da navegação, da criação de contas e dos destinos até ser reativado (flag de setor ativo no catálogo) |

---

## 10. Sequência de PRs

Depende do redesenho até R6 (linha de fila, painel de detalhe, `statusTag`). C0, C1 e C2 podem começar
antes, porque são quase todo backend.

| PR | Escopo | Testes principais |
| --- | --- | --- |
| C0 (feito) | Setor Cobrança (`cobranca`) nos CHECKs, catálogo e navegação; função da conta (`gerente`, `subgerente`, `colaborador`) na tela de Usuários; regra "Cobrança só abre com gerente ou subgerente"; Jurídico marcado como fora de uso (sai da navegação, das contas novas e dos destinos) | Cobrança sem função certa recebe 403 ao abrir; Jurídico some dos destinos; contas e chamados antigos intactos |
| C1 | Migration `0028`: novas colunas, novas situações, `ticket_events` com evento `created` para os antigos; serviço grava eventos em toda mudança | migração em SQLite e Postgres; chamados antigos intactos; append-only |
| C2 | Transições permitidas por papel (seção 4) + "aguardando solicitante" + confirmar/reabrir + fechamento automático | matriz de permissão; transição inválida recusada; volta automática ao responder |
| C3 | Comentários e notas internas (API + histórico no detalhe, página `#<area>/chamados/<id>`) | nota interna nunca sai para quem pede; redação aplicada |
| C4 | Abrir chamado em página, com categoria, prioridade pedida e "parecidos em aberto" | validação; master em nome de outro setor continua funcionando |
| C5 | Meus chamados (quem pede) agrupado por ação | só vê o próprio setor |
| C6 | Painel do atendente: fila com filtros, assumir, atribuir, prioridade | só o destino atende; atribuição só a conta ativa do destino |
| C7 | Prazos: política, calendário útil, cálculo e pausa | horário útil, feriado, pausa em aguardando |
| C8 | Não lidos e contadores na sidebar (`ticket_reads`) | contador por pessoa |
| C9 | Anexos (volume, rota autenticada, colar print) | tipo e tamanho recusados; download sem permissão = 403 |
| C10 | Relatórios + CSV | números conferidos com dados de teste |
| C11 | Avisos por e-mail | depende de D-04 |

Cada PR atualiza o `PLANO_MESTRE.md` (itens da fase e, no C0, a D-14 no registro de decisões).

---

## 11. Decisões (antes perguntas)

Respondidas pelo responsável em 12/12/2026: 1, 2 e 4. As outras ficaram com a aposta do plano,
conforme "o restante você pode decidir".

| # | Tema | Decisão |
| --- | --- | --- |
| 1 | Quem abre e quem atende | Financeiro: qualquer pessoa, para TI e Dev; Cobrança: gerente e subgerente, para TI e Dev; TI e Dev: qualquer pessoa, para qualquer outro setor; quem recebe responde |
| 2 | Colegas veem | Sim, todo o setor vê e comenta |
| 3 | Categorias | Listas da seção 5, em código, editadas por PR. Trocar pelas reais quando o TI e o Dev revisarem |
| 4 | Prioridade | Duas: pedida (quem abre) e de resolução (quem atende) |
| 5 | Fluxo | Novo → Em triagem → Em atendimento/desenvolvimento → Aguardando solicitante → Resolvido → Fechado; encerramentos sem ação, não era problema e duplicado |
| 6 | Fechamento automático | Resolvido fecha em 5 dias úteis sem resposta; reabre até 7 dias |
| 7 | Anexos | Sim: volume próprio, PNG/JPG/PDF/TXT/LOG, até 10 MB por arquivo e 5 por comentário. Guarda de 1 ano depois de fechado, até a D-07 dizer outra coisa |
| 8 | Avisos | Só dentro do Forge até a D-04 |
| 9 | Prazos | Tabela da seção 5 como padrão, editável pelo master; horário útil seg–sex 8h–18h, America/Sao_Paulo. No Dev, o prazo de resolução vale até "Criar issue" |
| 10 | Relatórios | Os seis da seção 8.5, com CSV, para atendentes (do próprio destino) e master |
| 11 | Atalhos | Sim (`j`/`k`/`a`/`r`), com a lista visível em "?" |

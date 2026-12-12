# Plano: redesenho do front-end do Forge

Estado: **aprovado em 12/12/2026**, com todas as apostas da seção 8. Nada do redesenho foi
implementado ainda. Base: `main` em `bb817ed`.

## Decisões de 12/12/2026 que mudam a navegação

- Setores em uso: Desenvolvimento, TI, Financeiro e Cobrança. Jurídico fica fora por enquanto:
  o seletor de área (R3) lista só os setores em uso.
- Todo setor começa só com a aba **Chamados**; o master libera as outras em Orquestração de setores
  (já feito, `sectors/access.py`). Consequência para R3 e R4: quem tem **uma aba só** não vê
  sidebar; vê a barra de topo com a marca, o nome da tela e a conta, e o conteúdo ocupa a largura.
  A sidebar volta sozinha quando o master liberar a segunda aba.
Skills usadas: `briefing-site` (variante "tela de sistema") e `design-sem-cara-de-ia`.

As capturas citadas estão em [`capturas-2026-12-12/`](capturas-2026-12-12/). Elas foram tiradas
num servidor local descartável (SQLite, contas e chamados fictícios), em 1440 px e em 375 px.

---

## 1. Brief (tela de sistema)

| Campo | Conteúdo |
| --- | --- |
| Tipo | Tela de sistema: painel interno com várias áreas |
| Negócio e público | Ferreira & Borzone. O Forge é o painel interno: Desenvolvimento (dev experiente, master), TI e setores que pedem ajuda (Jurídico, Financeiro e, em breve, Cobrança). Quem é de setor costuma ser novato no Forge e usa pouco. |
| Ação única por perfil | Dev: transformar contexto em tarefa ou investigação. Atendente (TI/Dev): resolver o próximo chamado. Pessoa de setor: abrir um chamado e saber em que pé ele está. |
| Vibe | Não se aplica a tela de sistema. Direção visual na seção 3. |
| Caminho | Entrar → cair na aba mais usada do próprio setor (hoje: Tarefas para dev, Chamados para setor) → trabalhar sem trocar de tela → voltar à fila. |
| Fica de fora | Landing page, ilustração, onboarding em carrossel, dashboard de "visão geral" com gráficos decorativos, modo compacto/confortável configurável, temas além de claro e escuro. |
| Convicção final | "Eu sei onde está cada coisa, e o Forge me mostra primeiro o que precisa de mim." |
| Tarefa principal | Por área, na seção 2. |
| Frequência e densidade | Por área, na seção 2 (apostas marcadas). |
| Materiais reais | Tokens de `app.css` (escala 12–26 px, espaço de 4 px, raios 4/6/8), vinho `#990000` da marca, logo F&B (Playfair só na marca), fontes Inter 400/600 servidas localmente, ícones de traço 16 px em `nav.js`, componentes `pageHeader`, `cardHead`, `emptyState`, `table-wrap`, `segmented`, `openModal`, sheet. Regras de design em `PLANO_MESTRE.md` §2.2. |
| O que falta | [TROCAR: logo F&B em SVG oficial]. [TROCAR: manual de marca da F&B, se existir, com o vinho exato e a fonte institucional]. [SUPOSIÇÃO: o vermelho `#D40B12` da tela de login não é cor oficial da marca]. |
| Referências | Nenhuma enviada. Só layout, se vierem. |
| Restrições | WCAG AA de contraste, alvo de toque ≥ 40 px (PLANO_MESTRE) e ≥ 44 px no celular (skill), texto ≥ 16 px em campos no celular (evita zoom no iOS), `prefers-reduced-motion`, sem emoji, sem gradiente, sem dado inventado na tela. LGPD: nada de dado de cliente em exemplo ou placeholder. |

---

## 2. Mapa do que existe hoje

**Front-end real:** `deploy/frontend/html/` (JS puro, servido por nginx). São 10,5 mil linhas:
`app.js` (4.439), `app.css` (2.724), `setores.js` (1.081), `conexoes.js` (1.015), `teia.js` (692),
`nav.js` (372), `theme.js` (92), `index.html` e `conexoes.html`.
**`frontend/` (React + Vite + Tailwind) é legado** (`docker-compose.yml` marcado como LEGADO).
Este plano não mexe nele; a proposta é apagá-lo num PR à parte (pergunta 9).

**Rotas:** `#<area>/<aba>` em `nav.js`. `/conexoes` é página separada, com cópia dos helpers.

| Área | Abas reais | Abas "em breve" |
| --- | --- | --- |
| Desenvolvimento | Tarefas, Investigação, Teia de contexto, Conexões (master), Agentes, Chamados | E-mail, Notas |
| TI | Chamados, Agentes | E-mail, Notas |
| Jurídico | Chamados, Agentes | Peças, Prazos, E-mail, Notas |
| Financeiro | Chamados, Agentes | Contas, Relatórios, E-mail, Notas |
| Configurações | Conta, Usuários e permissões, Orquestração de setores, GitHub, Aparência | Lembretes, IA e custos |
| Fora do shell | Login, troca obrigatória de senha | — |

**Design system atual:** tokens em `app.css:38-140` (tipografia, espaço, raio, altura de controle,
temas claro e escuro), Inter + Playfair (só na marca), 1 cor de destaque. Breakpoints usados:
1280, 1180, 960, 900, 860 e 600 px (o plano mestre oficializa só 1280, 1100, 960 e 600).

---

## 3. Diagnóstico por área

Apostas de uso marcadas com **(aposta)**; confirme ou corrija nas perguntas da seção 8.

### 3.1 Shell (sidebar, topo, navegação)

Tarefa: achar a aba certa e saber quem está logado. Uso: o dia inteiro.

O que dificulta:
- O master vê **4 áreas abertas ao mesmo tempo**, com 24 itens e 14 marcados "em breve"
  ([01](capturas-2026-12-12/01-dev-tarefas.jpg)). A sidebar rola antes de chegar a Financeiro.
- "Chamados" e "Agentes" aparecem 4 vezes cada. Sem o rótulo do grupo, não dá para saber de qual
  setor é o item.
- No celular, o topo ocupa duas faixas: seletor e aba numa, avatar e "Sair" sozinhos na outra
  ([15](capturas-2026-12-12/15-celular-ti-chamados.jpg)). Em Desenvolvimento o seletor de área
  some e as abas viram só ícones ([16](capturas-2026-12-12/16-celular-dev-agentes.jpg)).
- `/conexoes` mostra o usuário como `e-mail · owner · editor`; o resto do app mostra
  `Nome · Setor · master` ([11](capturas-2026-12-12/11-conexoes.jpg)).

Cara de genérico:
- Os rótulos de grupo em maiúsculas pequenas ("DESENVOLVIMENTO", "JURÍDICO").
- A pílula "em breve" repetida 14 vezes.
- A frase do rodapé ("Camada de produtividade. Sem dependência operacional da empresa.") é texto
  de documento de arquitetura, não ajuda quem usa.

### 3.2 Login

Tarefa: entrar. Uso: a cada 7 dias (prazo da sessão).

- É outra marca: vermelho `#D40B12`, faixas em gradiente, logotipo "FORGE" desenhado, enquanto o
  app usa vinho `#990000` e o monograma F&B ([00](capturas-2026-12-12/00-login.jpg)). Quem entra
  não reconhece o lugar onde caiu.
- Gradiente e brilho vão contra o próprio plano mestre (§2.2).

### 3.3 Tarefas (Desenvolvimento)

Tarefa: escrever o contexto, gerar o rascunho, revisar e publicar a issue. Uso: várias vezes por
dia, por dev experiente **(aposta)**. Densidade: média; o campo de contexto e o rascunho precisam
caber juntos.

- O formulário "Nova tarefa" ocupa a primeira dobra inteira; as listas "Publicadas" e
  "Rascunhos", que é onde o dev volta, ficam embaixo ([01](capturas-2026-12-12/01-dev-tarefas.jpg)).
- Três caixas do mesmo tamanho e mesma cor empilhadas: nada diz o que é mais importante.
- O campo de repositório mostra o nome técnico (`ferreiraeborzone/ferreiraeborzone_docs`).

### 3.4 Investigação

Tarefa: descrever o problema, escolher repositórios e rodar; depois ler a sugestão. Uso: algumas
vezes por semana **(aposta)**.

- A tela mistura três coisas: nova investigação, histórico e "Fontes", mais "Notas por issue"
  abaixo da dobra ([02](capturas-2026-12-12/02-dev-investigacao.jpg)).
- O quadro "Fontes" lista 5 integrações "Planejadas": informação de roadmap ocupando a coluna
  lateral do trabalho diário.
- Os 5 repositórios são checkboxes soltos, com o nome técnico completo e quebra irregular.

### 3.5 Teia de contexto

Tarefa: explorar o grafo de um repositório e abrir um nó. Uso: ocasional **(aposta)**.

- É a única tela sem cabeçalho de página: o título vira "Teia de contexto · Ativo" dentro de um
  card ([03](capturas-2026-12-12/03-dev-teia.jpg)).
- A coluna esquerda de 360 px fica com "Detalhe" vazio e uma tabela de índice com nomes quebrados
  em 3 linhas; o canvas, que é o motivo da tela, fica com o que sobra.
- 7 checkboxes de filtro numa linha só.

### 3.6 Agentes

Tarefa: master liga, pausa e aprova; pessoa de setor confere se a automação dela rodou. Uso:
master semanal; setor raramente **(aposta)**.

- A faixa de 4 números ("Agentes ativos 0 de 0", "Execuções hoje 0"...) aparece mesmo com tudo
  zerado ([04](capturas-2026-12-12/04-dev-agentes.jpg)). No celular empurra a lista para baixo da
  dobra ([16](capturas-2026-12-12/16-celular-dev-agentes.jpg)).
- "Ativos" vazio, "Aprovações pendentes" vazio e "Detalhe" vazio ao mesmo tempo: três avisos de
  "nada aqui".
- Os planejados repetem a pílula "Fase 1" em todas as linhas.

### 3.7 Chamados

Tarefa: setor abre e acompanha; TI e Dev atendem. Uso: atendente o dia inteiro; setor algumas vezes
por mês **(aposta)**. O plano completo da área está em
[`plano-chamados.md`](plano-chamados.md). Aqui, só o visual:

- A faixa de 4 contadores ocupa a mesma altura que a fila e não filtra nada ao clicar
  ([05](capturas-2026-12-12/05-dev-chamados.jpg)).
- O detalhe abre dentro da linha da tabela e empurra as outras linhas
  ([07](capturas-2026-12-12/07-ti-chamado-aberto.jpg)); não há espaço para conversa nem histórico.
- O modal "Abrir chamado" tem 6 campos e duas dicas pequenas; "Para quem" aparece como campo de
  texto desabilitado ([08](capturas-2026-12-12/08-abrir-chamado-modal.jpg)).
- A pessoa do setor vê "Sem descrição." e nenhuma resposta: não sabe se alguém leu
  ([14](capturas-2026-12-12/14-juridico-chamado-aberto.jpg)).

### 3.8 Telas "em breve"

- O cabeçalho tem o setor como subtítulo e a pílula "Em breve · Fase 6" à direita; o corpo é uma
  frase e uma tabela de agentes planejados ([09](capturas-2026-12-12/09-juridico-pecas-em-breve.jpg)).
  Está correto e discreto. Ajuste pequeno: o setor de Jurídico tem 4 destas telas; para quem é do
  setor, isso é mais da metade da sidebar sem uso.

### 3.9 Configurações

Tarefa: master cria contas e libera abas; todos trocam senha. Uso: raro.

- A tabela de usuários tem selects de setor e nível sempre visíveis, mesmo sem edição; "Desativar"
  em vermelho em todas as linhas ([10](capturas-2026-12-12/10-config-usuarios.jpg)). Um clique
  errado muda o setor de alguém.
- O botão vermelho "Novo usuário" fica colado no título do card.

### 3.10 Conexões

Tarefa: master cadastra e testa conexões somente leitura. Uso: raro.

- Página separada, com sidebar e helpers copiados (`conexoes.html:21-82`, `conexoes.js:16-557`).
- Quando a chave não está configurada, a tela inteira vira uma caixa vermelha de erro com o nome
  do arquivo do segredo ([11](capturas-2026-12-12/11-conexoes.jpg)). É um estado de configuração,
  não um erro de quem está olhando.

### 3.11 Problemas que se repetem em todas as telas

1. **Tudo é card com borda, do mesmo tamanho e do mesmo fundo.** A hierarquia vem só do título.
2. **Faixa de 4 contadores** em Agentes e Chamados: o padrão "grade de cards iguais".
3. **Três estados vazios ao mesmo tempo** na primeira visita.
4. **Nomes técnicos na interface**: repositório com organização, `owner · editor`, `http_500`.
5. **Mobile tratado como desktop empilhado**: sem barra fixa de ação, topo em duas faixas.
6. **Dois mapeamentos de status** (`app.js:946` e `setores.js:355`) com cores diferentes para a
   mesma ideia.

---

## 4. Direção visual proposta

Nome de trabalho: **"forja"**. O produto se chama Forge; a marca da empresa é vinho. A forja dá o
material concreto: aço (neutros frios), brasa (o vinho, só onde há calor: ação e atenção) e a marca
de punção numerada nas peças (números de chamado, issue e data em destaque).

### 4.1 Tipografia

A regra da skill manda descartar o primeiro palpite. Candidatas avaliadas:

| Candidata | A favor | Contra | Decisão |
| --- | --- | --- | --- |
| Inter (atual) | Já servida, legível | Primeiro palpite de qualquer painel; está na lista de "cara de IA" | Descartada como escolha nova; fica como fallback |
| **IBM Plex Sans + IBM Plex Mono** | Família com mono irmã para refs, issues e números de chamado; algarismos tabulares nítidos; desenho levemente mecânico, coerente com "forja" | Um pouco mais larga que Inter: tabelas perdem ~4% de largura | **Aposta** |
| Public Sans | Feita para formulários de governo, neutra e clara | Sem mono irmã; pouca personalidade | Alternativa |
| Atkinson Hyperlegible Next | Máxima legibilidade para quem é novato | Desenho chama atenção demais para uso o dia inteiro | Alternativa para o setor, se Plex não agradar |

- Escala mantida (12/13/14/16/20/26 px) e base de interface em 14 px. **Campos de formulário
  passam a 16 px no celular.**
- Títulos de página em 600, sem letter-spacing negativo exagerado. Rótulos de grupo da sidebar
  deixam de ser maiúsculas: caixa de frase em 13 px, cor `--muted`.
- Números (ids, contadores, datas, custo) em `tabular-nums`; chave de issue e número de chamado
  em Plex Mono.
- Playfair continua **só dentro do logo F&B**, como marca da empresa, nunca como fonte de título.

Isso muda o §2.2 do plano mestre ("Inter"). Pergunta 2.

### 4.2 Paleta

Origem registrada: vinho da marca F&B (`#990000`, real) + aço e brasa da forja.

| Papel | Claro | Escuro | Por quê |
| --- | --- | --- | --- |
| Fundo | `#F4F5F6` aço claro | `#111315` aço escuro | Sai do bege "papel" atual (`#F7F6F4`), que está na lista de padrões a evitar; o cinza frio deixa o vinho mais quente por contraste |
| Superfície | `#FFFFFF` | `#181B1E` | Uma superfície só por bloco de trabalho |
| Borda | `#DFE2E6` | `#2A2E33` | 1 px, como hoje |
| Texto | `#16181B` / secundário `#4A5058` / apagado `#6B727B` | `#ECEEF0` / `#B9BEC4` / `#8A9099` | Contraste AA conferido na implementação |
| Brasa (ação, item atual, foco) | `#990000` | `#C21F1F` texto / `#990000` fundo de botão | O vinho real; no escuro o texto precisa clarear para passar AA |
| Atenção (aguardando você, prazo perto) | `#9A5B00` | `#E0A040` | Âmbar de metal aquecido, não amarelo de alerta genérico |
| Sucesso | `#2F6B43` | `#6BBF86` | Mantido |
| Erro | vinho mais escuro `#7A0E0E` com fundo `#FBEDEC` | `#E35A5A` | Erro e marca não competem: erro sempre com ícone e texto |

Login passa a usar esta paleta. Saem o `#D40B12`, as faixas em gradiente e a linha brilhante.

### 4.3 Componentes

| Hoje | Proposta | Por quê |
| --- | --- | --- |
| Faixa de 4 contadores | **Linha de fila** no cabeçalho: "2 aguardando você · 1 em andamento · 1 resolvido esta semana", cada parte é um filtro clicável. Sem número quando é zero. | Mesma informação em 1 linha; vira ação |
| Card com borda em volta de tudo | **Seção sem caixa** (título + régua de 1 px) para listas; caixa só para o que é um objeto (um chamado, um rascunho, um formulário) | Hierarquia por espaço e tipografia, como diz o próprio cabeçalho de `app.css` |
| Detalhe expandido dentro da linha | **Painel lateral de detalhe** (lista à esquerda, detalhe à direita) em ≥ 1100 px; página própria no celular | Cabe conversa e histórico sem perder a fila |
| Três estados vazios juntos | **Um estado vazio por tela**, com a próxima ação; os blocos vazios secundários somem | Menos ruído na primeira visita |
| Pílula "em breve" em cada item | Itens "em breve" agrupados numa linha recolhida no fim da área: "Em breve: E-mail, Notas" | Corta 14 pílulas da sidebar |
| Pílula de status com ponto colorido, dois mapas | **Um só componente `statusTag`** com rótulo, cor por família (novo, em andamento, aguardando você, concluído, encerrado) e ícone de traço próprio para "aguardando você" | Um mapa, mesma cor em todas as telas |
| Select editável sempre visível em tabela | Texto + botão "Editar" que abre a linha em modo de edição | Evita mudança acidental |
| Botão primário vermelho em qualquer canto | **Um primário por tela**, no cabeçalho; no celular, barra fixa embaixo | Regra de CTA da skill adaptada a sistema |
| Ícones de traço 16 px | Mantidos; acrescentar 3 (aguardando você, anexo, comentário) no mesmo traço | Coerência com `nav.js` |

### 4.4 Navegação

- **Seletor de área no topo da sidebar** (Desenvolvimento, TI, Jurídico, Financeiro); a sidebar mostra
  só as abas da área escolhida. Quem é de setor não vê o seletor.
- Contador de "aguardando você" ao lado de Chamados (regra, sem IA).
- Celular: uma barra de topo única (logo, área, menu); abas da área numa barra inferior fixa de até
  5 itens com rótulo, não só ícone.
- Rodapé da sidebar: só tema, Configurações e conta. Sai a frase de arquitetura.

---

## 5. Mudanças por área, ordenadas por impacto

Impacto = quantas pessoas × quantas vezes por dia × quanto atrapalha hoje.

| # | Área | Mudança | Impacto |
| --- | --- | --- | --- |
| 1 | Shell | Seletor de área + sidebar de uma área só + "em breve" agrupado; topo único no celular | Todas as pessoas, toda tela |
| 2 | Tokens | Paleta "forja", fonte Plex, rótulos em caixa de frase, `statusTag` único | Todas as telas de uma vez |
| 3 | Chamados | Fila + painel de detalhe (ver plano de chamados) | Setores inteiros dependem dela |
| 4 | Login | Mesma marca do app, sem gradiente | Toda pessoa, a cada 7 dias; primeira impressão |
| 5 | Tarefas | Listas "Rascunhos" e "Publicadas" em cima; "Nova tarefa" como botão que abre o formulário em painel; nome curto do repositório | Dev, várias vezes ao dia |
| 6 | Agentes | Linha de fila no lugar dos 4 contadores; detalhe em painel lateral; "Planejados" recolhido por padrão para quem é de setor | Master semanal; setor confere status |
| 7 | Investigação | Separar "Nova investigação" (página) de "Histórico" (lista); "Fontes" sai da tela e vira texto de ajuda; repositórios como lista com nome curto | Dev, algumas vezes por semana |
| 8 | Teia | `pageHeader` padrão; coluna esquerda vira painel recolhível; canvas ocupa a largura; filtros num menu | Ocasional, mas é a tela mais quebrada |
| 9 | Configurações | Tabela de usuários em modo leitura + "Editar"; ação destrutiva só no menu da linha | Raro, mas evita erro grave |
| 10 | Conexões | Entrar no shell comum (`nav.js`); estado "não configurado" como aviso neutro com o passo a seguir | Raro, master |
| 11 | "Em breve" | Para quem é de setor, esconder as abas sem conteúdo atrás de "Em breve" (1 linha) | Setores |

---

## 6. Sequência de PRs

Cada PR é pequeno, testável e passa pela verificação da skill (1440 e 375 px, claro e escuro, sem
rolagem horizontal, toque ≥ 44 px, AA, reduced-motion), com capturas no PR.

| PR | Escopo | Arquivos principais | Depende de |
| --- | --- | --- | --- |
| R1 | Tokens "forja": paleta clara e escura, Plex Sans/Mono servidas localmente (licença OFL), `tabular-nums`, rótulos em caixa de frase. Sem mudar layout. | `app.css`, `fonts/` | aprovação da fonte e da paleta |
| R2 | `statusTag` único e remoção dos dois mapas de status | `app.js:946`, `setores.js:355`, `app.css` | R1 |
| R3 | Sidebar por área com seletor, "em breve" agrupado, rodapé enxuto, contador ao lado de Chamados | `nav.js`, `app.css` | R1 |
| R4 | Topo e navegação do celular (barra única + abas embaixo) | `nav.js`, `app.css` | R3 |
| R5 | Login na marca do app | `setores.js` (`renderLogin`), `app.css:2400-2620` | R1 |
| R6 | Componentes "linha de fila" e "painel de detalhe" (lista + detalhe) | `app.js`, `app.css` | R2 |
| R7 | Agentes com linha de fila e painel de detalhe | `app.js` (aba Agentes) | R6 |
| R8 | Tarefas: listas primeiro, formulário em painel, nome curto do repositório | `app.js` (aba Tarefas) | R6 |
| R9 | Investigação: nova × histórico; "Fontes" fora | `app.js` (aba Investigação) | R6 |
| R10 | Teia com `pageHeader`, painel recolhível e filtros em menu | `app.js`, `teia.js`, `app.css:1261`, `:1339`, `:1752` | R1 |
| R11 | Configurações: usuários em modo leitura + editar | `setores.js` | R2 |
| R12 | Conexões dentro do shell comum (fecha o item 10 do plano mestre §8) | `conexoes.html`, `conexoes.js`, `nav.js` | R3 |
| R13 | Remover o `frontend/` legado (React) | `frontend/`, `docker-compose.yml` | pergunta 9 |

Os PRs de chamados (plano à parte) entram depois de R6, porque usam a fila e o painel de detalhe.

---

## 7. Lista de `[TROCAR]` e suposições

- [TROCAR: logo F&B oficial em SVG].
- [TROCAR: manual de marca, se existir: vinho exato e fonte institucional].
- [SUPOSIÇÃO: `#D40B12` do login não é cor oficial].
- [SUPOSIÇÃO: as frequências de uso marcadas como "aposta" na seção 3].
- [SUPOSIÇÃO: ninguém usa o `frontend/` React].

## 8. Perguntas (respondidas)

Aprovadas em 12/12/2026: valem todas as apostas abaixo. Na 1, os setores que usam o Forge são
Financeiro, Cobrança e TI (Jurídico ainda não). Na 7, sem logo em SVG: segue o monograma atual.

1. **Frequência e pressa.** Aposta: dev usa Tarefas e Chamados o dia todo; TI usa Chamados o dia
   todo; Jurídico e Financeiro abrem 1 a 4 chamados por mês e quase não usam Agentes.
   Alternativas: (b) Jurídico e Financeiro abrem chamados toda semana; (c) Agentes é a tela que os
   setores mais abrem.
2. **Fonte.** Aposta: IBM Plex Sans + Plex Mono (troca Inter e muda o §2.2 do plano mestre).
   Alternativas: (b) manter Inter e mudar só paleta e componentes; (c) Public Sans.
3. **Paleta.** Aposta: neutros frios "aço" + vinho. Alternativas: (b) manter o bege atual e mudar só
   componentes; (c) neutros frios no escuro e bege no claro.
4. **Densidade.** Aposta: o que nunca pode sumir sem rolar é a fila (lista) e o que está
   "aguardando você"; contadores podem virar uma linha. Alternativa: (b) os contadores grandes
   são importantes para a gestão e ficam.
5. **Navegação do master.** Aposta: seletor de área, uma área por vez. Alternativa: (b) manter todas
   as áreas abertas, só recolhidas por padrão.
6. **Login.** Aposta: mesma marca do app (vinho e F&B), sem o "FORGE" desenhado. Alternativa: (b)
   manter o visual atual do login, que foi feito de propósito.
7. **Materiais.** Existe logo oficial em SVG e manual de marca da F&B? Aposta: não; usamos o
   monograma atual.
8. **Celular.** Aposta: o celular importa só para pessoas de setor abrindo e acompanhando chamado;
   para dev, basta não quebrar. Alternativa: (b) dev também usa no celular.
9. **`frontend/` React.** Aposta: é legado e pode ser apagado num PR próprio. Alternativa: (b)
   manter por enquanto.

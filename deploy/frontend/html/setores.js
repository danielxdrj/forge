// Login por e-mail e senha, usuários, chamados, orquestração de setores e detalhe das tarefas.
// Carregado antes de app.js, que entrega os utilitários (el, api, state, render…) em ForgeSetores(ui).
(function (global) {
  "use strict";

  var SECTOR_LABELS = { desenvolvimento: "Desenvolvimento", ti: "TI", juridico: "Jurídico", financeiro: "Financeiro" };
  var STATUS = {
    aberto: ["status-warn", "Aberto"],
    em_andamento: ["status-ok", "Em andamento"],
    resolvido: ["status-muted", "Resolvido"],
    sem_acao: ["status-muted", "Sem ação necessária"],
    nao_era_problema: ["status-muted", "Não era problema"],
  };
  var MESSAGES = {
    invalid_credentials: "E-mail ou senha incorretos.",
    locked: "Muitas tentativas. Espere 15 minutos e tente de novo.",
    weak_password: "A senha precisa ter pelo menos 8 caracteres e não pode ser o próprio e-mail.",
    wrong_password: "A senha atual não confere.",
    same_password: "A senha nova precisa ser diferente da atual.",
    invalid_email: "Informe um e-mail válido.",
    email_taken: "Já existe uma conta com este e-mail.",
    invalid_sector: "Escolha o setor.",
    master_only_development: "Master é sempre do setor Desenvolvimento.",
    last_master: "Este é o único master. Promova outra pessoa antes.",
    cannot_change_self: "Você não pode alterar a própria conta aqui.",
    not_local: "Esta conta entra pelo GitHub e não tem senha no Forge.",
    invalid_title: "Escreva um título de até 160 caracteres.",
    invalid_description: "A descrição passou de 4000 caracteres.",
    invalid_system: "Escolha o sistema.",
    invalid_target: "Escolha para quem vai o chamado.",
    issue_exists: "Este chamado já tem issue.",
    forbidden: "Você não tem acesso a isto.",
    gh_missing: "O GitHub CLI não está disponível no servidor.",
    gh_not_logged: "O GitHub CLI do servidor não está autenticado.",
    gh_error: "O GitHub recusou a operação.",
    password_change_required: "Troque a senha provisória para continuar.",
  };

  function message(code) {
    return MESSAGES[code] || "Não foi possível concluir (" + (code || "erro") + ").";
  }

  global.ForgeSetores = function (ui) {
    var el = ui.el;
    var api = ui.api;
    var state = ui.state;
    var st = {
      login: { busy: false, error: "", email: "" },
      gate: { busy: false, error: "" },
      tickets: { bySector: {}, error: "", open: {}, busy: false, filter: "abertos" },
      users: { items: null, error: "" },
      access: { data: null, agents: [], error: "" },
      gh: { pending: null, timer: null, error: "" },
      task: { open: {}, detail: {} },
    };
    state.setores = st;

    function who() {
      return state.who || {};
    }

    function field(label, control, hint) {
      var id = control.id || "f-" + Math.random().toString(36).slice(2, 8);
      control.id = id;
      return el("div", { class: "field" }, [
        el("label", { for: id, text: label }),
        control,
        hint ? el("p", { class: "field-hint", text: hint }) : null,
      ]);
    }

    function errorLine(text) {
      return text ? el("p", { class: "banner banner-error", role: "alert", text: text }) : null;
    }

    // --- Entrar -----------------------------------------------------------------------------
    function renderLogin(root) {
      var email = el("input", {
        type: "email", name: "email", autocomplete: "username", required: true,
        placeholder: "voce@ferreiraeborzone.com.br", value: st.login.email,
      });
      var password = el("input", { type: "password", name: "password", autocomplete: "current-password", required: true });
      var submit = el("button", {
        type: "submit", class: "primary", text: st.login.busy ? "Entrando…" : "Entrar",
        disabled: st.login.busy ? "disabled" : null,
      });
      var form = el("form", {
        class: "auth-form", novalidate: true,
        onSubmit: async function (ev) {
          ev.preventDefault();
          if (st.login.busy) {
            return;
          }
          st.login.email = email.value.trim();
          st.login.busy = true;
          st.login.error = "";
          ui.render();
          var res = await api("/api/auth/login/password", {
            method: "POST", body: { email: st.login.email, password: password.value },
          });
          st.login.busy = false;
          if (!res.ok) {
            st.login.error = message(res.data.error);
            ui.render();
            var again = document.querySelector(".auth-form input[type=password]");
            if (again) {
              again.focus();
            }
            return;
          }
          st.login.email = "";
          await ui.afterLogin();
        },
      }, [
        el("h2", { text: "Entrar" }),
        el("p", { class: "auth-lead", text: "Use o e-mail e a senha que o Desenvolvimento criou para você." }),
        errorLine(st.login.error),
        field("E-mail", email),
        field("Senha", password),
        submit,
        el("p", { class: "auth-foot", text: "Esqueceu a senha? Peça uma nova ao Desenvolvimento." }),
      ]);
      root.appendChild(el("div", { class: "auth" }, [
        el("aside", { class: "auth-brand" }, [
          el("span", { class: "auth-mark", "aria-hidden": "true" }, [
            document.createTextNode("F"), el("span", { class: "auth-amp", text: "&" }), document.createTextNode("B"),
          ]),
          el("div", { class: "auth-brand-text" }, [
            el("strong", { text: "Forge" }),
            el("p", { text: "Chamados, automações e tarefas de cada setor da Ferreira & Borzone, num só lugar." }),
          ]),
        ]),
        form,
      ]));
      if (!st.login.busy) {
        (st.login.email ? password : email).focus();
      }
    }

    // --- Troca obrigatória da senha provisória --------------------------------------------
    function passwordForm(opts) {
      var current = el("input", { type: "password", autocomplete: "current-password", required: true });
      var fresh = el("input", { type: "password", autocomplete: "new-password", required: true, minlength: "8" });
      var again = el("input", { type: "password", autocomplete: "new-password", required: true, minlength: "8" });
      return el("form", {
        class: opts.cls || "",
        novalidate: true,
        onSubmit: async function (ev) {
          ev.preventDefault();
          if (st.gate.busy) {
            return;
          }
          if (fresh.value !== again.value) {
            st.gate.error = "A confirmação não é igual à senha nova.";
            ui.render();
            return;
          }
          st.gate.busy = true;
          st.gate.error = "";
          var res = await api("/api/auth/password", { method: "POST", body: { current: current.value, new: fresh.value } });
          st.gate.busy = false;
          if (!res.ok) {
            st.gate.error = message(res.data.error);
            ui.render();
            return;
          }
          await ui.loadWhoami();
          ui.showToast("Senha trocada.");
          if (opts.onDone) {
            opts.onDone();
          }
          ui.render();
          if (opts.reload) {
            await ui.loadAll();
          }
        },
      }, [
        errorLine(st.gate.error),
        field(opts.currentLabel || "Senha atual", current),
        field("Senha nova", fresh, "Pelo menos 8 caracteres."),
        field("Repita a senha nova", again),
        el("div", { class: "actions" }, [
          el("button", { type: "submit", class: "primary", text: "Trocar senha" }),
          opts.onCancel ? el("button", { type: "button", class: "quiet", text: "Cancelar", onClick: opts.onCancel }) : null,
        ]),
      ]);
    }

    function renderPasswordGate(root) {
      root.appendChild(el("section", { class: "card gate-card" }, [
        el("h2", { text: "Crie a sua senha" }),
        el("p", { class: "muted", text: "Você entrou com uma senha provisória. Escolha uma senha só sua para continuar." }),
        passwordForm({ currentLabel: "Senha provisória", reload: true }),
      ]));
    }

    // --- Chamados ---------------------------------------------------------------------------
    function ticketSector() {
      return ui.routeSector();
    }

    async function loadChamados() {
      var sector = ticketSector();
      var own = sector === who().sector;
      var res = await api("/api/tickets" + (own ? "" : "?sector=" + encodeURIComponent(sector)));
      if (res.ok) {
        st.tickets.bySector[sector] = res.data;
        st.tickets.error = "";
      } else {
        st.tickets.error = message(res.data.error);
      }
    }

    function statusPill(status) {
      var s = STATUS[status] || ["status-muted", status];
      return el("span", { class: "status " + s[0], text: s[1] });
    }

    async function ticketAction(path, body, done) {
      st.tickets.busy = true;
      ui.render();
      var res = await api(path, { method: "POST", body: body || {} });
      st.tickets.busy = false;
      if (!res.ok) {
        ui.showToast(message(res.data.error));
      } else if (done) {
        done(res.data);
      }
      await loadChamados();
      ui.render();
    }

    function ticketDetail(ticket, data, received) {
      var facts = el("dl", { class: "meta-list ticket-facts" }, [
        el("dt", { text: "O que deu ruim" }), el("dd", { text: ticket.item || "—" }),
        ticket.system_label ? el("dt", { text: "Sistema" }) : null,
        ticket.system_label ? el("dd", { text: ticket.system_label }) : null,
        el("dt", { text: "Aberto por" }), el("dd", { text: ticket.created_by_login + " · " + ui.fmtDateTime(ticket.created_at) }),
      ]);
      var children = [
        facts,
        el("p", { class: "ticket-desc", text: ticket.description || "Sem descrição." }),
      ];
      if (ticket.issue_url) {
        children.push(el("p", { class: "ticket-issue" }, [
          el("span", { class: "muted", text: "Issue no backlog: " }),
          ui.safeLink(ticket.issue_url, ticket.issue_repo.split("/").pop() + " #" + ticket.issue_url.split("/").pop()),
        ]));
      }
      if (received && data.can_handle) {
        var busy = st.tickets.busy ? "disabled" : null;
        var select = el("select", { "aria-label": "Situação do chamado", disabled: busy });
        Object.keys(STATUS).forEach(function (key) {
          var opt = el("option", { value: key, text: STATUS[key][1] });
          opt.selected = key === ticket.status;
          select.appendChild(opt);
        });
        select.addEventListener("change", function () {
          ticketAction("/api/tickets/" + ticket.id + "/status", { status: select.value }, function () {
            ui.showToast("Situação atualizada.");
          });
        });
        var actions = [el("label", { class: "ticket-status-label", text: "Situação" }), select];
        if (ticket.target === "desenvolvimento" && !ticket.issue_url && ui.isEditor()) {
          actions.push(el("button", {
            type: "button", class: "primary sm", text: "Criar issue", disabled: busy,
            title: "Cria a issue no repositório do " + (ticket.system_label || "sistema") + " e põe no backlog",
            onClick: function () {
              ticketAction("/api/tickets/" + ticket.id + "/issue", {}, function (out) {
                ui.showToast(out.board === "ok" ? "Issue criada e adicionada ao backlog." : "Issue criada. Não foi possível adicionar ao backlog.");
              });
            },
          }));
        }
        children.push(el("div", { class: "ticket-actions" }, actions));
      }
      return el("div", { class: "exec-detail ticket-detail" }, children);
    }

    function ticketTable(tickets, data, received) {
      var table = el("table", { class: "ticket-table" });
      table.appendChild(el("thead", null, [el("tr", null, [
        el("th", { text: "Chamado" }),
        el("th", { text: received ? "Setor" : "Para" }),
        el("th", { text: "Situação" }),
        el("th", { text: "Aberto em" }),
      ])]));
      var tbody = el("tbody");
      tickets.forEach(function (ticket) {
        var key = (received ? "r" : "s") + ticket.id;
        var open = !!st.tickets.open[key];
        function toggle() {
          st.tickets.open[key] = !st.tickets.open[key];
          ui.render();
        }
        tbody.appendChild(el("tr", {
          class: "exec-row" + (open ? " open" : ""), tabindex: "0", "aria-expanded": open ? "true" : "false",
          onClick: toggle,
          onKeydown: function (ev) {
            if (ev.key === "Enter" || ev.key === " ") {
              ev.preventDefault();
              toggle();
            }
          },
        }, [
          el("td", { "data-label": "Chamado" }, [
            el("span", { class: "ticket-number", text: "#" + ticket.id }),
            el("span", { class: "cell-strong", text: ticket.title }),
          ]),
          el("td", { "data-label": received ? "Setor" : "Para", text: received ? ticket.origin_label : ticket.target_label }),
          el("td", { "data-label": "Situação" }, [statusPill(ticket.status)]),
          el("td", { "data-label": "Aberto em", class: "cell-when", text: ui.fmtDateTime(ticket.created_at) }),
        ]));
        if (open) {
          tbody.appendChild(el("tr", { class: "exec-detail-row" }, [
            el("td", { colspan: "4" }, [ticketDetail(ticket, data, received)]),
          ]));
        }
      });
      table.appendChild(tbody);
      return el("div", { class: "table-wrap" }, [table]);
    }

    function openTicketModal(data) {
      var opts = data.options;
      var form = { target: opts.targets.length === 1 ? opts.targets[0].id : "", system: "", item: "", title: "", description: "", error: "", busy: false };
      ui.openModal({
        title: "Abrir chamado",
        subtitle: "Conte o que parou de funcionar. Quem recebe vê na hora.",
        build: function (body, close) {
          function paint() {
            body.replaceChildren();
            var target = el("select", { required: true });
            target.appendChild(el("option", { value: "", text: "Escolha…" }));
            opts.targets.forEach(function (t) {
              var o = el("option", { value: t.id, text: t.label });
              o.selected = form.target === t.id;
              target.appendChild(o);
            });
            target.addEventListener("change", function () {
              keep();
              form.target = target.value;
              paint();
            });
            var system = el("select");
            system.appendChild(el("option", { value: "", text: "Escolha…" }));
            opts.systems.forEach(function (s) {
              var o = el("option", { value: s.id, text: s.label });
              o.selected = form.system === s.id;
              system.appendChild(o);
            });
            var item = el("select");
            item.appendChild(el("option", { value: "", text: "Escolha…" }));
            opts.items.forEach(function (name) {
              var o = el("option", { value: name, text: name });
              o.selected = form.item === name;
              item.appendChild(o);
            });
            var title = el("input", { type: "text", maxlength: "160", value: form.title, placeholder: "Ex.: a planilha de fechamento não preenche desde ontem" });
            var description = el("textarea", { rows: "5", maxlength: "4000", placeholder: "O que você fez, o que esperava e o que aconteceu." });
            description.value = form.description;
            function keep() {
              form.system = system.value;
              form.item = item.value;
              form.title = title.value;
              form.description = description.value;
            }
            body.appendChild(errorLine(form.error) || document.createTextNode(""));
            body.appendChild(el("div", { class: "field-grid" }, [
              opts.targets.length > 1
                ? field("Para quem", target)
                : field("Para quem", el("input", { type: "text", value: opts.targets[0].label, disabled: "disabled" })),
              form.target === "desenvolvimento"
                ? field("Sistema", system, "A issue será criada no repositório deste sistema.")
                : null,
            ]));
            body.appendChild(field("O que deu ruim", item, "A automação ou a parte do sistema com problema."));
            body.appendChild(field("Título", title));
            body.appendChild(field("Descrição", description, "Não cole senhas nem tokens aqui."));
            body.appendChild(el("div", { class: "actions modal-actions" }, [
              el("button", {
                type: "button", class: "primary", text: form.busy ? "Enviando…" : "Enviar chamado",
                disabled: form.busy ? "disabled" : null,
                onClick: async function () {
                  keep();
                  if (!form.target) {
                    form.error = message("invalid_target");
                    paint();
                    return;
                  }
                  form.busy = true;
                  form.error = "";
                  paint();
                  var res = await api("/api/tickets", { method: "POST", body: {
                    target: form.target, system: form.system, item: form.item, title: form.title, description: form.description,
                  } });
                  form.busy = false;
                  if (!res.ok) {
                    form.error = message(res.data.error);
                    paint();
                    return;
                  }
                  close();
                  ui.showToast("Chamado #" + res.data.id + " enviado para " + res.data.target_label + ".");
                  await loadChamados();
                  ui.render();
                },
              }),
              el("button", { type: "button", class: "quiet", text: "Cancelar", onClick: close }),
            ]));
          }
          paint();
        },
      });
    }

    function renderChamados(root) {
      var sector = ticketSector();
      var label = SECTOR_LABELS[sector] || sector;
      var data = st.tickets.bySector[sector];
      var receives = sector === "ti" || sector === "desenvolvimento";
      root.appendChild(ui.pageHeader(
        "Chamados · " + label,
        receives
          ? "Chamados que o setor recebeu e os que ele abriu para outros setores."
          : "Peça ajuda ao TI ou ao Desenvolvimento e acompanhe a resposta.",
        data && data.can_open ? [el("button", {
          type: "button", class: "primary", text: "Abrir chamado", onClick: function () { openTicketModal(data); },
        })] : null,
      ));
      if (st.tickets.error) {
        root.appendChild(errorLine(st.tickets.error));
      }
      if (!data) {
        root.appendChild(el("section", { class: "card" }, [el("p", { class: "muted", text: st.tickets.error ? "" : "Carregando…" })]));
        return;
      }
      if (receives) {
        var c = data.counts;
        root.appendChild(el("div", { class: "metric-grid ticket-metrics" }, [
          ui.metricCard("warn", c.aberto, null, "Abertos"),
          ui.metricCard("core", c.em_andamento, null, "Em andamento"),
          ui.metricCard("ok", c.resolvido, null, "Resolvidos"),
          ui.metricCard("core", c.sem_acao + c.nao_era_problema, null, "Encerrados sem ação"),
        ]));
        var onlyOpen = st.tickets.filter === "abertos";
        var list = data.received.filter(function (t) {
          return !onlyOpen || t.status === "aberto" || t.status === "em_andamento";
        });
        var filter = el("div", { class: "segmented segmented-compact", role: "radiogroup", "aria-label": "Filtro" },
          [["abertos", "Em aberto"], ["todos", "Todos"]].map(function (opt) {
            var active = st.tickets.filter === opt[0];
            return el("button", {
              type: "button", role: "radio", "aria-checked": active ? "true" : "false",
              class: "segmented-option" + (active ? " active" : ""),
              onClick: function () { st.tickets.filter = opt[0]; ui.render(); },
            }, [el("span", { class: "segmented-title", text: opt[1] })]);
          }));
        var card = el("section", { class: "card" }, [ui.cardHead("Recebidos", [ui.countLabel(list.length), filter])]);
        card.appendChild(list.length
          ? ticketTable(list, data, true)
          : ui.emptyState(onlyOpen ? "Nenhum chamado em aberto" : "Nenhum chamado recebido", "Quando um setor abrir um chamado, ele aparece aqui."));
        root.appendChild(card);
      }
      var sent = el("section", { class: "card" }, [ui.cardHead(receives ? "Abertos por este setor" : "Chamados do setor", [ui.countLabel(data.sent.length)])]);
      sent.appendChild(data.sent.length
        ? ticketTable(data.sent, data, false)
        : ui.emptyState("Nenhum chamado aberto", data.can_open ? "Use “Abrir chamado” quando algo parar de funcionar." : "Este setor ainda não abriu chamados."));
      root.appendChild(sent);
    }

    // --- Configurações: conta ---------------------------------------------------------------
    function renderConta(body) {
      var w = who();
      body.appendChild(ui.settingRow("Identidade", w.local ? (w.name || "Conta do Forge") : "Conta do GitHub.", el("span", { class: "mono", text: w.email || w.login || "—" })));
      body.appendChild(ui.settingRow("Setor e nível", "Definidos pelo Desenvolvimento.", el("span", {
        text: (SECTOR_LABELS[w.sector] || "Sem setor") + " · " + (w.level === "master" ? "Master" : "Usuário"),
      })));
      if (w.local) {
        if (st.gate.editing) {
          body.appendChild(el("div", { class: "setting-form" }, [passwordForm({
            onDone: function () { st.gate.editing = false; },
            onCancel: function () { st.gate.editing = false; st.gate.error = ""; ui.render(); },
          })]));
        } else {
          body.appendChild(ui.settingRow("Senha", "Trocar a senha encerra as suas outras sessões.", el("button", {
            type: "button", text: "Trocar senha", onClick: function () { st.gate.editing = true; ui.render(); },
          })));
        }
      }
      body.appendChild(ui.settingRow("Verificação em duas etapas", "Código de um app autenticador a cada login.", ui.soonButton("Ativar", 2)));
    }

    // --- Configurações: usuários ------------------------------------------------------------
    async function loadUsers() {
      var res = await api("/api/users");
      if (res.ok) {
        st.users.items = res.data.users || [];
        st.users.error = "";
      } else {
        st.users.error = message(res.data.error);
      }
    }

    async function userAction(path, body, okText) {
      var res = await api(path, { method: "POST", body: body });
      ui.showToast(res.ok ? okText : message(res.data.error));
      await loadUsers();
      ui.render();
      return res.ok;
    }

    function sectorSelect(selected, onlyDev) {
      var select = el("select", { "aria-label": "Setor" });
      Object.keys(SECTOR_LABELS).forEach(function (key) {
        if (onlyDev && key !== "desenvolvimento") {
          return;
        }
        var o = el("option", { value: key, text: SECTOR_LABELS[key] });
        o.selected = key === selected;
        select.appendChild(o);
      });
      return select;
    }

    function openUserModal() {
      var form = { name: "", email: "", sector: "ti", level: "usuario", error: "", busy: false };
      ui.openModal({
        title: "Novo usuário",
        subtitle: "A pessoa entra com a senha provisória e cria a própria no primeiro acesso.",
        build: function (body, close) {
          function paint() {
            body.replaceChildren();
            var name = el("input", { type: "text", maxlength: "120", value: form.name });
            var email = el("input", { type: "email", value: form.email, placeholder: "setor@ferreiraeborzone.com.br", autocomplete: "off" });
            var level = el("select");
            [["usuario", "Usuário: vê só o próprio setor"], ["master", "Master: vê e altera tudo"]].forEach(function (opt) {
              var o = el("option", { value: opt[0], text: opt[1] });
              o.selected = form.level === opt[0];
              level.appendChild(o);
            });
            var sector = sectorSelect(form.level === "master" ? "desenvolvimento" : form.sector, form.level === "master");
            var password = el("input", { type: "password", autocomplete: "new-password", minlength: "8" });
            function keep() {
              form.name = name.value;
              form.email = email.value;
              form.sector = sector.value;
            }
            level.addEventListener("change", function () {
              keep();
              form.level = level.value;
              paint();
            });
            body.appendChild(errorLine(form.error) || document.createTextNode(""));
            body.appendChild(el("div", { class: "field-grid" }, [field("Nome", name), field("E-mail", email)]));
            body.appendChild(el("div", { class: "field-grid" }, [field("Nível", level), field("Setor", sector)]));
            body.appendChild(field("Senha provisória", password, "Pelo menos 8 caracteres. Passe para a pessoa por um canal seguro."));
            body.appendChild(el("div", { class: "actions modal-actions" }, [
              el("button", {
                type: "button", class: "primary", text: form.busy ? "Criando…" : "Criar usuário",
                disabled: form.busy ? "disabled" : null,
                onClick: async function () {
                  keep();
                  var secret = password.value;
                  form.busy = true;
                  form.error = "";
                  paint();
                  var res = await api("/api/users", { method: "POST", body: {
                    name: form.name, email: form.email, sector: form.sector, level: form.level, password: secret,
                  } });
                  form.busy = false;
                  if (!res.ok) {
                    form.error = message(res.data.error);
                    paint();
                    return;
                  }
                  close();
                  ui.showToast("Usuário criado.");
                  await loadUsers();
                  ui.render();
                },
              }),
              el("button", { type: "button", class: "quiet", text: "Cancelar", onClick: close }),
            ]));
          }
          paint();
        },
      });
    }

    function openResetModal(user) {
      ui.openModal({
        title: "Redefinir senha",
        subtitle: user.email + " sai de todas as sessões e cria uma senha nova ao entrar.",
        build: function (body, close) {
          var password = el("input", { type: "password", autocomplete: "new-password", minlength: "8" });
          var error = el("p", { class: "field-hint field-error", role: "alert" });
          body.appendChild(field("Senha provisória", password, "Pelo menos 8 caracteres."));
          body.appendChild(error);
          body.appendChild(el("div", { class: "actions modal-actions" }, [
            el("button", {
              type: "button", class: "primary", text: "Redefinir senha",
              onClick: async function () {
                var res = await api("/api/users/" + encodeURIComponent(user.id) + "/password", {
                  method: "POST", body: { password: password.value },
                });
                if (!res.ok) {
                  error.textContent = message(res.data.error);
                  return;
                }
                close();
                ui.showToast("Senha redefinida.");
                await loadUsers();
                ui.render();
              },
            }),
            el("button", { type: "button", class: "quiet", text: "Cancelar", onClick: close }),
          ]));
        },
      });
    }

    function renderUsuarios(body, head) {
      if (!ui.isOwner()) {
        body.appendChild(el("p", { class: "muted", text: "Só master gerencia usuários e permissões." }));
        return;
      }
      head.appendChild(el("button", { type: "button", class: "primary sm", text: "Novo usuário", onClick: openUserModal }));
      if (st.users.error) {
        body.appendChild(errorLine(st.users.error));
      }
      if (!st.users.items) {
        body.appendChild(el("p", { class: "muted", text: "Carregando…" }));
        return;
      }
      var table = el("table", { class: "users-table" });
      table.appendChild(el("thead", null, [el("tr", null, [
        el("th", { text: "Pessoa" }), el("th", { text: "Setor" }), el("th", { text: "Nível" }),
        el("th", { text: "Situação" }), el("th", { text: "", "aria-label": "Ações" }),
      ])]));
      var tbody = el("tbody");
      st.users.items.forEach(function (user) {
        var me = user.id === who().identity;
        var master = user.level === "master";
        var path = "/api/users/" + encodeURIComponent(user.id);
        var sector = sectorSelect(user.sector, master);
        sector.disabled = master;
        sector.addEventListener("change", function () {
          userAction(path + "/state", { sector: sector.value }, "Setor alterado. A pessoa precisa entrar de novo.");
        });
        var level = el("select", { "aria-label": "Nível" });
        [["usuario", "Usuário"], ["master", "Master"]].forEach(function (opt) {
          var o = el("option", { value: opt[0], text: opt[1] });
          o.selected = user.level === opt[0];
          level.appendChild(o);
        });
        level.disabled = me || (!master && user.sector !== "desenvolvimento");
        level.title = level.disabled && !me ? "Só quem é de Desenvolvimento pode ser master" : "";
        level.addEventListener("change", function () {
          userAction(path + "/level", { level: level.value }, "Nível alterado.");
        });
        var actions = [];
        if (user.local) {
          actions.push(el("button", { type: "button", class: "quiet sm", text: "Redefinir senha", onClick: function () { openResetModal(user); } }));
        }
        if (!me) {
          actions.push(el("button", {
            type: "button", class: "quiet sm" + (user.active ? " danger" : ""), text: user.active ? "Desativar" : "Reativar",
            onClick: function () {
              userAction(path + "/state", { active: !user.active }, user.active ? "Conta desativada." : "Conta reativada.");
            },
          }));
        }
        tbody.appendChild(el("tr", { class: user.active ? "" : "row-off" }, [
          el("td", { "data-label": "Pessoa" }, [
            el("span", { class: "cell-strong", text: user.name || user.login }),
            el("span", { class: "user-sub", text: user.local ? user.email : "GitHub · " + user.login }),
          ]),
          el("td", { "data-label": "Setor" }, [sector]),
          el("td", { "data-label": "Nível" }, [level]),
          el("td", { "data-label": "Situação" }, [el("span", {
            class: "status " + (user.active ? (user.must_change ? "status-warn" : "status-ok") : "status-muted"),
            text: user.active ? (user.must_change ? "Senha provisória" : "Ativa") : "Desativada",
          })]),
          el("td", { class: "cell-actions" }, actions),
        ]));
      });
      table.appendChild(tbody);
      body.appendChild(el("div", { class: "table-wrap" }, [table]));
      body.appendChild(el("p", { class: "setting-note", text: "Usuário vê só os chamados e as automações do próprio setor, sem alterar nada. Master é sempre de Desenvolvimento." }));
    }

    // --- Configurações: orquestração de setores ----------------------------------------------
    async function loadAccess() {
      var out = await Promise.all([api("/api/sectors/access"), api("/api/agents")]);
      if (out[0].ok) {
        st.access.data = out[0].data;
        st.access.error = "";
      } else {
        st.access.error = message(out[0].data.error);
      }
      if (out[1].ok) {
        st.access.agents = out[1].data.agents || [];
      }
    }

    function switchControl(label, checked, onChange) {
      var input = el("input", { type: "checkbox", class: "switch-input", role: "switch", "aria-label": label });
      input.checked = checked;
      input.addEventListener("change", function () { onChange(input.checked); });
      return el("label", { class: "switch" }, [input, el("span", { class: "switch-track", "aria-hidden": "true" })]);
    }

    function renderSetores(body) {
      if (!ui.isOwner()) {
        body.appendChild(el("p", { class: "muted", text: "Só master orquestra os setores." }));
        return;
      }
      if (st.access.error) {
        body.appendChild(errorLine(st.access.error));
      }
      if (!st.access.data) {
        body.appendChild(el("p", { class: "muted", text: "Carregando…" }));
        return;
      }
      body.appendChild(el("p", { class: "setting-note", text: "Escolha o que cada setor enxerga e quais automações dele ficam ligadas. Vale na hora para quem está logado." }));
      st.access.data.sectors.forEach(function (sector) {
        var block = el("div", { class: "orq-sector" }, [el("h3", { text: sector.label })]);
        var tabs = el("div", { class: "orq-list" });
        sector.tabs.forEach(function (tab) {
          tabs.appendChild(el("div", { class: "orq-row" }, [
            el("span", { text: tab.label }),
            switchControl(tab.label + " em " + sector.label, tab.enabled, async function (value) {
              var res = await api("/api/sectors/access", { method: "POST", body: { sector: sector.id, tab: tab.id, enabled: value } });
              if (res.ok) {
                st.access.data = res.data;
                ui.showToast(tab.label + (value ? " liberada para " : " retirada de ") + sector.label + ".");
              } else {
                ui.showToast(message(res.data.error));
              }
              ui.render();
            }),
          ]));
        });
        block.appendChild(el("p", { class: "orq-k", text: "Áreas liberadas" }));
        block.appendChild(tabs);
        var agents = st.access.agents.filter(function (a) { return a.sector === sector.id; });
        block.appendChild(el("p", { class: "orq-k", text: "Automações" }));
        if (!agents.length) {
          block.appendChild(el("p", { class: "muted orq-empty", text: "Nenhuma automação ativa neste setor ainda." }));
        } else {
          var list = el("div", { class: "orq-list" });
          agents.forEach(function (agent) {
            list.appendChild(el("div", { class: "orq-row" }, [
              el("span", { text: agent.name }),
              switchControl(agent.name, agent.status !== "paused", async function (value) {
                var res = await api("/api/agents/" + encodeURIComponent(agent.id), {
                  method: "POST", body: { status: value ? "active" : "paused" },
                });
                ui.showToast(res.ok ? agent.name + (value ? " ligado." : " pausado.") : message(res.data.error));
                await loadAccess();
                ui.render();
              }),
            ]));
          });
          block.appendChild(list);
        }
        body.appendChild(block);
      });
    }

    // --- Configurações: GitHub --------------------------------------------------------------
    function stopGhPoll() {
      if (st.gh.timer) {
        global.clearInterval(st.gh.timer);
        st.gh.timer = null;
      }
    }

    async function connectGithub() {
      st.gh.error = "";
      var res = await api("/api/auth/github/link/start", { method: "POST", body: {} });
      if (!res.ok) {
        st.gh.error = message(res.data.error);
        ui.render();
        return;
      }
      st.gh.pending = res.data;
      ui.render();
      stopGhPoll();
      st.gh.timer = global.setInterval(async function () {
        var poll = await api("/api/auth/github/link/status");
        if (!poll.ok || poll.data.status === "pending") {
          return;
        }
        stopGhPoll();
        st.gh.pending = null;
        if (poll.data.status === "linked") {
          await ui.loadWhoami();
          ui.showToast("GitHub conectado: " + poll.data.github.login + ".");
        } else {
          st.gh.error = "A conexão não foi concluída. Tente de novo.";
        }
        ui.render();
      }, 2000);
    }

    function renderGithub(body) {
      if (!ui.isEditor()) {
        body.appendChild(el("p", { class: "muted", text: "A conexão com o GitHub é só para o Desenvolvimento." }));
        return;
      }
      var gh = who().github;
      if (st.gh.error) {
        body.appendChild(errorLine(st.gh.error));
      }
      body.appendChild(ui.settingRow(
        "Conta conectada",
        gh ? "Usada para identificar você no GitHub." : "Nenhuma conta do GitHub ligada a este usuário.",
        gh ? el("span", { class: "mono", text: gh.login }) : el("span", { class: "muted", text: "—" }),
      ));
      if (st.gh.pending) {
        body.appendChild(el("div", { class: "setting-form" }, [
          el("p", { text: "Abra o endereço no GitHub e informe o código:" }),
          el("p", null, [ui.safeLink(st.gh.pending.verification_uri)]),
          el("p", { class: "code login-code", text: st.gh.pending.user_code }),
          el("p", { class: "login-wait muted" }, [
            el("span", { class: "spinner", "aria-hidden": "true" }),
            el("span", { text: "Aguardando autorização no GitHub…" }),
          ]),
        ]));
      } else if (who().local) {
        body.appendChild(ui.settingRow("Conectar", "Abre a autorização do GitHub. O Forge não guarda o seu token.", el("button", {
          type: "button", class: gh ? "" : "primary", text: gh ? "Trocar conta" : "Conectar GitHub", onClick: connectGithub,
        })));
      }
      body.appendChild(el("p", { class: "setting-note", text: "Hoje as issues são criadas pela conta do GitHub instalada no servidor. Criar em nome de cada pessoa ainda depende de uma decisão (D-13 do plano mestre)." }));
    }

    async function loadConfig(tab) {
      if (tab === "usuarios" && ui.isOwner()) {
        await loadUsers();
      } else if (tab === "setores" && ui.isOwner()) {
        await loadAccess();
      }
    }

    // --- Tarefas: detalhe da linha aberta ---------------------------------------------------
    async function toggleTask(task) {
      st.task.open[task.id] = !st.task.open[task.id];
      ui.render({ keepState: false });
      if (!st.task.open[task.id] || st.task.detail[task.id] || !task.issue_url) {
        return;
      }
      var res = await api("/api/tasks/" + encodeURIComponent(task.id) + "/detail");
      st.task.detail[task.id] = res.ok ? res.data : { error: message(res.data.error) };
      ui.render();
    }

    // Markdown simples da issue, sem innerHTML: títulos, listas e parágrafos.
    function markdownBlock(text) {
      var box = el("div", { class: "task-body" });
      var list = null;
      String(text || "").split(/\r?\n/).forEach(function (raw) {
        var line = raw.replace(/\s+$/, "");
        var heading = /^#{1,6}\s+(.*)$/.exec(line);
        var bullet = /^\s*[-*]\s+(?:\[( |x|X)\]\s+)?(.*)$/.exec(line);
        if (bullet) {
          if (!list) {
            list = el("ul");
            box.appendChild(list);
          }
          var mark = bullet[1] === undefined ? "" : (bullet[1] === " " ? "☐ " : "☑ ");
          list.appendChild(el("li", { text: mark + bullet[2] }));
          return;
        }
        list = null;
        if (heading) {
          box.appendChild(el("h4", { text: heading[1] }));
        } else if (line.trim()) {
          box.appendChild(el("p", { text: line.replace(/\*\*(.+?)\*\*/g, "$1") }));
        }
      });
      return box;
    }

    function taskDetailNode(task) {
      var d = st.task.detail[task.id];
      if (!task.issue_url) {
        return el("div", { class: "exec-detail task-detail" }, [
          el("p", { class: "muted", text: "Rascunho ainda não publicado. Abra o rascunho acima para revisar e confirmar." }),
          task.branch ? el("p", { class: "mono", text: task.branch }) : null,
        ]);
      }
      if (!d) {
        return el("div", { class: "exec-detail task-detail" }, [el("p", { class: "muted", text: "Carregando a issue…" })]);
      }
      if (d.error) {
        return el("div", { class: "exec-detail task-detail" }, [el("p", { class: "field-hint field-error", text: d.error })]);
      }
      var facts = el("div", { class: "task-facts" }, [
        el("span", { class: "status " + (d.state === "open" ? "status-ok" : "status-muted"), text: d.state === "open" ? "Aberta" : "Fechada" }),
        d.assignees && d.assignees.length ? el("span", { text: "Responsável: " + d.assignees.join(", ") }) : null,
        task.branch ? el("span", { class: "mono", text: task.branch }) : null,
      ].concat((d.labels || []).map(function (name) {
        return el("span", { class: "pill pill-outline", text: name });
      })));
      return el("div", { class: "exec-detail task-detail" }, [facts, markdownBlock(d.body || "Issue sem descrição.")]);
    }

    return {
      st: st,
      sectorLabel: function (id) { return SECTOR_LABELS[id] || ""; },
      renderLogin: renderLogin,
      renderPasswordGate: renderPasswordGate,
      renderChamados: renderChamados,
      loadChamados: loadChamados,
      renderConta: renderConta,
      renderUsuarios: renderUsuarios,
      renderSetores: renderSetores,
      renderGithub: renderGithub,
      loadConfig: loadConfig,
      toggleTask: toggleTask,
      isTaskOpen: function (id) { return !!st.task.open[id]; },
      taskDetailNode: taskDetailNode,
      reset: function () {
        stopGhPoll();
        st.tickets.bySector = {};
        st.users.items = null;
        st.access.data = null;
        st.task.detail = {};
        st.task.open = {};
        st.gh.pending = null;
      },
    };
  };
})(window);

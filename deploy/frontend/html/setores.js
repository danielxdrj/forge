// Login por e-mail e senha, usuários, chamados, orquestração de setores e detalhe das tarefas.
// Carregado antes de app.js, que entrega os utilitários (el, api, state, render…) em ForgeSetores(ui).
(function (global) {
  "use strict";

  var SECTOR_LABELS = {
    desenvolvimento: "Desenvolvimento", ti: "TI", juridico: "Jurídico", financeiro: "Financeiro", cobranca: "Cobrança",
  };
  // Fora de uso (decisão de 12/12/2026): não aparece para conta nova nem como destino.
  var INACTIVE_SECTORS = { juridico: true };
  var JOB_ROLES = [["gerente", "Gerente"], ["subgerente", "Subgerente"], ["colaborador", "Colaborador"]];
  // Artigo do nome do setor: "a Cobrança", "o TI".
  function artigo(label) {
    return label === "Cobrança" ? "a" : "o";
  }
  function aoA(label) {
    return label === "Cobrança" ? "à" : "ao";
  }
  // Uma linha para quem escolhe o destino saber o que cada setor resolve.
  var TARGET_HINTS = {
    ti: "Computador, acesso, impressora, rede ou e-mail.",
    desenvolvimento: "Erro ou melhoria nos sistemas FEB, COB, Gestão ou no Forge.",
  };

  // Destino sem dica própria: um setor que precisa fazer ou responder algo.
  function targetHint(t) {
    return TARGET_HINTS[t.id] || "Pendência que " + artigo(t.label) + " " + t.label + " precisa resolver ou responder.";
  }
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
    inactive_sector: "Este setor não está em uso.",
    invalid_job_role: "Escolha a função.",
    lead_only: "Na Cobrança, só gerente e subgerente abrem chamado.",
    sector_inactive: "Este setor não está em uso.",
    last_master: "Este é o único master. Promova outra pessoa antes.",
    cannot_change_self: "Você não pode alterar a própria conta aqui.",
    invalid_tabs: "Escolha só áreas do setor da pessoa.",
    tabs_beyond_own: "Você só pode liberar as áreas que você mesmo tem.",
    invalid_level: "Escolha o nível.",
    not_found: "Usuário não encontrado.",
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
      users: { items: null, scope: null, sector: "", error: "" },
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
    // Layout da referência aprovada: identidade do Forge à esquerda, formulário à direita.
    var SVG_NS = "http://www.w3.org/2000/svg";

    function svg(tag, attrs, children) {
      var node = document.createElementNS(SVG_NS, tag);
      Object.keys(attrs || {}).forEach(function (key) { node.setAttribute(key, String(attrs[key])); });
      (children || []).forEach(function (child) { node.appendChild(child); });
      return node;
    }

    var EYE = "M2.5 12s3.5-6.5 9.5-6.5S21.5 12 21.5 12s-3.5 6.5-9.5 6.5S2.5 12 2.5 12z";
    var AUTH_ICONS = {
      mail: [["rect", { x: 3, y: 5, width: 18, height: 14, rx: 2 }], ["path", { d: "M3.5 7.5l8.5 6 8.5-6" }]],
      lock: [
        ["rect", { x: 5, y: 11, width: 14, height: 9.5, rx: 2 }], ["path", { d: "M8 11V8a4 4 0 0 1 8 0v3" }],
        ["path", { d: "M12 15v2" }],
      ],
      eye: [["path", { d: EYE }], ["circle", { cx: 12, cy: 12, r: 2.8 }]],
      eyeOff: [["path", { d: EYE }], ["circle", { cx: 12, cy: 12, r: 2.8 }], ["path", { d: "M4 4l16 16" }]],
      login: [
        ["path", { d: "M14 4h4a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-4" }], ["path", { d: "M4 12h11M11 8l4 4-4 4" }],
      ],
      moon: [["path", { d: "M20 14.2A8 8 0 0 1 9.8 4a8 8 0 1 0 10.2 10.2z" }]],
      sun: [
        ["circle", { cx: 12, cy: 12, r: 4 }],
        ["path", { d: "M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4" }],
      ],
      help: [
        ["circle", { cx: 12, cy: 12, r: 9 }],
        ["path", { d: "M9.6 9.4a2.5 2.5 0 1 1 3.6 2.3c-.8.4-1.2 1-1.2 1.8" }], ["path", { d: "M12 16.7v.1" }],
      ],
    };

    function authIcon(name) {
      return svg("svg", {
        class: "auth-icon", viewBox: "0 0 24 24", width: 20, height: 20, fill: "none", stroke: "currentColor",
        "stroke-width": 1.6, "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true",
      }, (AUTH_ICONS[name] || []).map(function (shape) { return svg(shape[0], shape[1]); }));
    }

    // Símbolo do Forge: um F angular em duas faixas. A mesma forma, grande e apagada, é o fundo.
    function forgeMark(cls) {
      return svg("svg", { class: cls, viewBox: "0 0 80 62", "aria-hidden": "true" }, [
        svg("polygon", { class: "fm-a", points: "0,16 16,0 80,0 68,16 24,16 16,24 16,46 0,62" }),
        svg("polygon", { class: "fm-b", points: "16,38 28,26 62,26 50,42 34,42 16,60" }),
      ]);
    }

    // Letras de traço reto, largas e espaçadas, como na marca.
    function forgeWord() {
      var letters = [
        "M0,28 V0 H22 M0,13 H17",
        "M5,0 H19 Q24,0 24,5 V23 Q24,28 19,28 H5 Q0,28 0,23 V5 Q0,0 5,0 Z",
        "M0,28 V0 H19 Q24,0 24,5 V9 Q24,14 19,14 H0 M14,14 L24,28",
        "M24,6 V5 Q24,0 19,0 H5 Q0,0 0,5 V23 Q0,28 5,28 H19 Q24,28 24,23 V15 H13",
        "M22,0 H0 V28 H22 M0,14 H17",
      ];
      return svg("svg", {
        class: "auth-word", viewBox: "-3 -3 238 34", fill: "none", stroke: "currentColor",
        "stroke-width": 5, "stroke-linejoin": "miter", "aria-hidden": "true",
      }, letters.map(function (d, i) {
        return svg("path", { d: d, transform: "translate(" + (i * 52) + ",0)" });
      }));
    }

    function authDecor() {
      var fade = svg("linearGradient", {
        id: "auth-line-fade", gradientUnits: "userSpaceOnUse", x1: 0, y1: 0, x2: 760, y2: 0,
      }, [
        svg("stop", { offset: 0, "stop-color": "#D40B12" }),
        svg("stop", { offset: 0.55, "stop-color": "#D40B12", "stop-opacity": 0.9 }),
        svg("stop", { offset: 1, "stop-color": "#D40B12", "stop-opacity": 0 }),
      ]);
      return el("div", { class: "auth-decor", "aria-hidden": "true" }, [
        svg("svg", { class: "auth-line auth-line-tl", viewBox: "0 0 760 220", fill: "none" }, [
          svg("defs", null, [fade]),
          svg("polyline", {
            points: "0,212 95,118 245,118 340,33 760,33", stroke: "url(#auth-line-fade)", "stroke-width": 1.5,
          }),
        ]),
        svg("svg", { class: "auth-line auth-line-br", viewBox: "0 0 220 300", fill: "none" }, [
          svg("polyline", { points: "220,70 50,300", stroke: "#D40B12", "stroke-width": 1.5 }),
        ]),
      ]);
    }

    function renderLogin(root) {
      var intro = !st.login.shown;
      st.login.shown = true;
      var email = el("input", {
        type: "email", name: "email", class: "auth-input", autocomplete: "username", required: true,
        placeholder: "E-mail corporativo", "aria-label": "E-mail corporativo", value: st.login.email,
      });
      var password = el("input", {
        type: "password", name: "password", class: "auth-input auth-input-toggle", autocomplete: "current-password",
        required: true, placeholder: "Senha", "aria-label": "Senha",
      });
      // Mostrar/ocultar troca só o tipo do campo: a senha digitada não se perde.
      var toggle = el("button", {
        type: "button", class: "auth-toggle", "aria-label": "Mostrar senha", "aria-pressed": "false",
        onClick: function () {
          var show = password.type === "password";
          password.type = show ? "text" : "password";
          toggle.setAttribute("aria-label", show ? "Ocultar senha" : "Mostrar senha");
          toggle.setAttribute("aria-pressed", show ? "true" : "false");
          toggle.replaceChildren(authIcon(show ? "eye" : "eyeOff"));
        },
      }, [authIcon("eyeOff")]);
      var submit = el("button", {
        type: "submit", class: "auth-submit" + (st.login.busy ? " is-busy" : ""),
        disabled: st.login.busy ? "disabled" : null, "aria-busy": st.login.busy ? "true" : null,
      }, [
        st.login.busy ? el("span", { class: "auth-spinner", "aria-hidden": "true" }) : authIcon("login"),
        el("span", { text: st.login.busy ? "Entrando…" : "Entrar" }),
      ]);
      var helpText = el("p", {
        class: "auth-help-text", id: "auth-help-text", hidden: true,
        text: "Esqueceu a senha? Peça uma nova ao Desenvolvimento.",
      });
      var help = el("button", {
        type: "button", class: "auth-help", "aria-expanded": "false", "aria-controls": "auth-help-text",
        onClick: function () {
          helpText.hidden = !helpText.hidden;
          help.setAttribute("aria-expanded", helpText.hidden ? "false" : "true");
        },
      }, [authIcon("help"), el("span", { text: "Precisa de ajuda?" })]);
      var form = el("form", {
        class: "auth-form", novalidate: true, "aria-label": "Entrar",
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
            var again = document.querySelector(".auth-form input[name=password]");
            if (again) {
              again.focus();
            }
            return;
          }
          st.login.email = "";
          st.login.shown = false;
          await ui.afterLogin();
        },
      }, [
        el("p", { class: "auth-lead", text: "Acesse o Forge para continuar." }),
        errorLine(st.login.error),
        el("div", { class: "auth-field" }, [authIcon("mail"), email]),
        el("div", { class: "auth-field" }, [authIcon("lock"), password, toggle]),
        submit,
        el("div", { class: "auth-or", "aria-hidden": "true" }, [el("span", { text: "ou" })]),
        help,
        helpText,
      ]);
      // Tema: mesma preferência de Configurações › Tema (theme.js), trocada sem redesenhar a tela.
      var themeBtn = el("button", {
        type: "button", class: "auth-theme",
        onClick: function () {
          var dark = document.documentElement.getAttribute("data-theme") === "dark";
          if (window.ForgeTheme) {
            window.ForgeTheme.set(dark ? "light" : "dark");
          }
          paintTheme();
        },
      });
      function paintTheme() {
        var dark = document.documentElement.getAttribute("data-theme") === "dark";
        var label = dark ? "Usar tema claro" : "Usar tema escuro";
        themeBtn.setAttribute("aria-label", label);
        themeBtn.setAttribute("title", label);
        themeBtn.replaceChildren(authIcon(dark ? "sun" : "moon"));
      }
      paintTheme();
      var screen = el("div", { class: "auth" + (intro ? " auth-intro" : "") }, [
        authDecor(),
        el("aside", { class: "auth-brand" }, [
          forgeMark("auth-watermark"),
          el("div", { class: "auth-logo", role: "img", "aria-label": "Forge" }, [forgeMark("auth-mark"), forgeWord()]),
        ]),
        el("div", { class: "auth-divider", "aria-hidden": "true" }),
        el("div", { class: "auth-panel" }, [form]),
        themeBtn,
      ]);
      root.appendChild(screen);
      if (intro) {
        // A entrada dura menos de 2 s; tirar a classe garante a tela visível mesmo se a
        // animação não rodar (aba em segundo plano, por exemplo).
        window.setTimeout(function () { screen.classList.remove("auth-intro"); }, 2200);
      }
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
      var single = opts.targets.length === 1 ? opts.targets[0] : null;
      var form = { target: single ? single.id : "", system: "", item: "", title: "", description: "", error: "", busy: false };
      ui.openModal({
        title: single ? "Abrir chamado " + paraO(single.label) : "Abrir chamado",
        subtitle: (data.on_behalf ? "Em nome do setor " : "Do setor ") + data.sector_label + ". " +
          "Conte o que precisa ser feito. Quem recebe vê na hora.",
        build: function (body, close) {
          function paint() {
            body.replaceChildren();
            // O destino é sempre uma escolha visível, mesmo quando só há um: nada de campo cinza.
            var target = el("div", { class: "segmented ticket-targets", role: "radiogroup", "aria-label": "Para quem" },
              opts.targets.map(function (t) {
                var active = form.target === t.id;
                return el("button", {
                  type: "button", role: "radio", "aria-checked": active ? "true" : "false",
                  class: "segmented-option" + (active ? " active" : ""),
                  onClick: function () {
                    if (!active) {
                      keep();
                      form.target = t.id;
                      form.error = "";
                      paint();
                    }
                  },
                }, [
                  el("span", { class: "segmented-title", text: t.label }),
                  el("span", { class: "segmented-sub", text: targetHint(t) }),
                ]);
              }));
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
            body.appendChild(el("div", { class: "field" }, [
              el("label", { text: "Para quem" }),
              target,
              single ? el("p", { class: "field-hint", text: "O setor " + data.sector_label + " abre chamado só " + paraO(single.label) + "." }) : null,
            ]));
            if (form.target === "desenvolvimento") {
              body.appendChild(field("Sistema", system, "A issue será criada no repositório deste sistema."));
            }
            // "O que deu ruim" só faz sentido para quem resolve problema (TI e Desenvolvimento).
            if (form.target === "ti" || form.target === "desenvolvimento") {
              body.appendChild(field("O que deu ruim", item, "A automação ou a parte do sistema com problema."));
            }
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
                    origin: data.sector, target: form.target, system: form.system, item: form.item, title: form.title,
                    description: form.description,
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

    // "Desenvolvimento" -> "para o Desenvolvimento". Todos os setores atuais pedem "o".
    function paraO(label) {
      return "para " + artigo(label) + " " + label;
    }

    // Destinos possíveis do setor olhado, por extenso: "para o Desenvolvimento" ou "para outros setores".
    function destinos(data) {
      var targets = (data && data.options && data.options.targets) || [];
      return targets.length === 1 ? paraO(targets[0].label) : "para outros setores";
    }

    function openLabel(data) {
      var targets = (data && data.options && data.options.targets) || [];
      return targets.length === 1 ? "Abrir chamado " + paraO(targets[0].label) : "Abrir chamado";
    }

    function renderChamados(root) {
      var sector = ticketSector();
      var label = SECTOR_LABELS[sector] || sector;
      var data = st.tickets.bySector[sector];
      // TI e Desenvolvimento recebem de todos; os demais só quando o Desenvolvimento abre para eles.
      var receives = sector === "ti" || sector === "desenvolvimento" || Boolean(data && data.received.length);
      root.appendChild(ui.pageHeader(
        "Chamados · " + label,
        receives
          ? "Chamados que chegam " + aoA(label) + " " + label + " e os que " + artigo(label) + " " + label + " abriu " + destinos(data) + "."
          : data && data.lead_only && !data.can_open
            ? "Acompanhe os chamados que a gerência do setor abriu para o TI e o Desenvolvimento."
            : "Peça ajuda ao TI ou ao Desenvolvimento e acompanhe a resposta.",
        data && data.can_open ? [el("button", {
          type: "button", class: "primary", text: openLabel(data), onClick: function () { openTicketModal(data); },
        })] : null,
      ));
      if (st.tickets.error) {
        root.appendChild(errorLine(st.tickets.error));
      }
      if (!data) {
        root.appendChild(el("section", { class: "card" }, [el("p", { class: "muted", text: st.tickets.error ? "" : "Carregando…" })]));
        return;
      }
      if (data.lead_only && !data.can_open) {
        root.appendChild(el("p", { class: "setting-note", text: "Na " + label + ", só gerente e subgerente abrem chamado. Você acompanha os chamados do setor." }));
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
      var targets = data.options.targets || [];
      var sentTitle = !receives
        ? "Chamados do setor"
        : targets.length === 1 ? "Enviados " + aoA(targets[0].label) + " " + targets[0].label : "Enviados a outros setores";
      var sent = el("section", { class: "card" }, [ui.cardHead(sentTitle, [ui.countLabel(data.sent.length)])]);
      sent.appendChild(data.sent.length
        ? ticketTable(data.sent, data, false)
        : ui.emptyState("Nenhum chamado enviado", data.can_open
          ? "Use “" + openLabel(data) + "” quando precisar de ajuda."
          : data.lead_only ? "Quem abre chamado pelo setor é a gerência. Os chamados aparecem aqui."
            : "Este setor ainda não abriu chamados."));
      root.appendChild(sent);
    }

    // --- Configurações: conta ---------------------------------------------------------------
    function renderConta(body) {
      var w = who();
      body.appendChild(ui.settingRow("Identidade", w.local ? (w.name || "Conta do Forge") : "Conta do GitHub.", el("span", { class: "mono", text: w.email || w.login || "—" })));
      body.appendChild(ui.settingRow("Setor e nível", "Definidos pelo Desenvolvimento.", el("span", {
        text: (SECTOR_LABELS[w.sector] || "Sem setor") + " · " + ({ master: "Master", admin: "Admin" }[w.level] || "Usuário"),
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

    // --- Usuários: Configurações e a aba Usuários de cada setor ------------------------------
    // Quem gerencia: master (tudo), admin de Desenvolvimento (usuário e admin de qualquer setor)
    // e admin de outro setor (só usuário do próprio setor). O servidor decide; a tela só ajuda.
    var LEVEL_LABELS = { master: "Master", admin: "Admin", usuario: "Usuário" };

    function levelHint(level, sector) {
      if (level === "master") {
        return "Master: vê e altera tudo";
      }
      if (level === "admin") {
        return sector === "desenvolvimento"
          ? "Admin: trabalha como dev e cria usuários de todos os setores"
          : "Admin: cria e edita os usuários do setor";
      }
      return "Usuário: usa só as áreas liberadas";
    }

    // Master e admin de Desenvolvimento veem todas as áreas; as abas não se aplicam a eles.
    function seesAll(level, sector) {
      return level === "master" || (level === "admin" && sector === "desenvolvimento");
    }

    async function loadUsers(sector) {
      var key = sector || "";
      var res = await api("/api/users" + (key ? "?sector=" + encodeURIComponent(key) : ""));
      st.users.sector = key;
      if (res.ok) {
        st.users.items = res.data.users || [];
        st.users.scope = res.data.scope || null;
        st.users.error = "";
      } else {
        st.users.items = [];
        st.users.error = message(res.data.error);
      }
    }

    async function userAction(path, body, okText) {
      var res = await api(path, { method: "POST", body: body || {} });
      ui.showToast(res.ok ? okText : message(res.data.error));
      await loadUsers(st.users.sector);
      ui.render();
      return res.ok;
    }

    function scope() {
      return st.users.scope || { sectors: [], levels: [], tabs: {}, defaults: {}, tab_ceiling: null };
    }

    // Abas que quem está logado pode liberar no setor (admin de setor: só as que ele tem).
    function tabChoices(sector) {
      var sc = scope();
      return (sc.tabs[sector] || []).filter(function (tab) {
        return !sc.tab_ceiling || sc.tab_ceiling.indexOf(tab.id) >= 0;
      });
    }

    function tabLabel(sector, id) {
      var found = (scope().tabs[sector] || []).filter(function (tab) { return tab.id === id; })[0];
      return found ? found.label : id;
    }

    function sectorSelect(selected, allowed) {
      var select = el("select", { "aria-label": "Setor" });
      var keys = (allowed && allowed.length ? allowed : Object.keys(SECTOR_LABELS)).slice();
      if (selected && keys.indexOf(selected) < 0) {
        keys.push(selected);
      }
      keys.forEach(function (key) {
        if (INACTIVE_SECTORS[key] && key !== selected) {
          return;
        }
        var o = el("option", { value: key, text: SECTOR_LABELS[key] + (INACTIVE_SECTORS[key] ? " (fora de uso)" : "") });
        o.selected = key === selected;
        select.appendChild(o);
      });
      return select;
    }

    function levelSelect(selected, allowed, sector) {
      var select = el("select", { "aria-label": "Nível" });
      var keys = allowed.slice();
      if (selected && keys.indexOf(selected) < 0) {
        keys.unshift(selected);
      }
      ["master", "admin", "usuario"].forEach(function (key) {
        if (keys.indexOf(key) < 0) {
          return;
        }
        var o = el("option", { value: key, text: sector === undefined ? LEVEL_LABELS[key] : levelHint(key, sector) });
        o.selected = key === selected;
        select.appendChild(o);
      });
      return select;
    }

    function roleSelect(selected) {
      var select = el("select", { "aria-label": "Função" });
      JOB_ROLES.forEach(function (opt) {
        var o = el("option", { value: opt[0], text: opt[1] });
        o.selected = (selected || "colaborador") === opt[0];
        select.appendChild(o);
      });
      return select;
    }

    // Caixas das áreas. chosen = null segue o padrão do setor. Devolve { node, value() }.
    function areasPicker(sector, chosen) {
      var useDefault = chosen === null || chosen === undefined;
      var defaults = scope().defaults[sector] || [];
      var picked = (useDefault ? defaults : chosen).slice();
      var box = el("div", { class: "areas-pick" });
      var def = el("input", { type: "checkbox" });
      def.checked = useDefault;
      var inputs = [];
      function paint() {
        box.replaceChildren();
        box.appendChild(el("label", { class: "areas-default" }, [def, el("span", { text: "Seguir o padrão do setor" })]));
        var list = el("div", { class: "areas-list" });
        inputs = [];
        tabChoices(sector).forEach(function (tab) {
          var input = el("input", { type: "checkbox", value: tab.id });
          input.checked = (def.checked ? defaults : picked).indexOf(tab.id) >= 0;
          input.disabled = def.checked;
          input.addEventListener("change", function () {
            picked = inputs.filter(function (i) { return i.checked; }).map(function (i) { return i.value; });
          });
          inputs.push(input);
          list.appendChild(el("label", { class: "areas-item" }, [input, el("span", { text: tab.label })]));
        });
        box.appendChild(list);
      }
      def.addEventListener("change", function () {
        if (!def.checked && picked.length === 0) {
          picked = defaults.slice();
        }
        paint();
      });
      paint();
      return {
        node: box,
        value: function () { return def.checked ? null : picked.slice(); },
      };
    }

    function areasText(user) {
      if (seesAll(user.level, user.sector)) {
        return "Todas";
      }
      var names = (user.tabs || []).map(function (id) { return tabLabel(user.sector, id); });
      return (names.length ? names.join(", ") : "Nenhuma") + (user.custom_tabs ? "" : " (padrão do setor)");
    }

    function openUserModal(fixedSector) {
      var sc = scope();
      var sectors = fixedSector ? [fixedSector] : sc.sectors;
      var form = {
        name: "", email: "", sector: fixedSector || sectors[0] || "ti",
        level: sc.levels.indexOf("usuario") >= 0 ? "usuario" : sc.levels[0], job_role: "colaborador",
        tabs: null, error: "", busy: false,
      };
      ui.openModal({
        title: "Novo usuário" + (fixedSector ? " · " + (SECTOR_LABELS[fixedSector] || fixedSector) : ""),
        subtitle: "A pessoa entra com a senha provisória e cria a própria no primeiro acesso.",
        build: function (body, close) {
          var picker = null;
          function paint() {
            body.replaceChildren();
            var name = el("input", { type: "text", maxlength: "120", value: form.name });
            var email = el("input", { type: "email", value: form.email, placeholder: "pessoa@ferreiraeborzone.com.br", autocomplete: "off" });
            var level = levelSelect(form.level, sc.levels.filter(function (lv) {
              return lv !== "master" || form.sector === "desenvolvimento";
            }), form.sector);
            var sector = sectorSelect(form.sector, sectors);
            sector.disabled = sectors.length <= 1;
            var role = roleSelect(form.job_role);
            var password = el("input", { type: "password", autocomplete: "new-password", minlength: "8" });
            function keep() {
              form.name = name.value;
              form.email = email.value;
              form.job_role = role.value;
              if (picker) {
                form.tabs = picker.value();
              }
            }
            level.addEventListener("change", function () { keep(); form.level = level.value; paint(); });
            sector.addEventListener("change", function () {
              keep();
              form.sector = sector.value;
              form.tabs = null;
              if (form.level === "master" && form.sector !== "desenvolvimento") {
                form.level = "usuario";
              }
              paint();
            });
            body.appendChild(errorLine(form.error) || document.createTextNode(""));
            body.appendChild(el("div", { class: "field-grid" }, [field("Nome", name), field("E-mail", email)]));
            body.appendChild(el("div", { class: "field-grid" }, [field("Setor", sector), field("Nível", level)]));
            body.appendChild(field("Função", role, "Na Cobrança, só gerente e subgerente abrem chamado."));
            picker = null;
            if (seesAll(form.level, form.sector)) {
              body.appendChild(el("p", { class: "setting-note", text: "Vê todas as áreas de todos os setores." }));
            } else {
              picker = areasPicker(form.sector, form.tabs);
              body.appendChild(field("Áreas", picker.node, "O que a pessoa vê no setor. Dá para mudar depois."));
            }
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
                  var payload = {
                    name: form.name, email: form.email, sector: form.sector, level: form.level,
                    job_role: form.job_role, password: secret,
                  };
                  if (!seesAll(form.level, form.sector) && form.tabs !== null) {
                    payload.tabs = form.tabs;
                  }
                  var res = await api("/api/users", { method: "POST", body: payload });
                  form.busy = false;
                  if (!res.ok) {
                    form.error = message(res.data.error);
                    paint();
                    return;
                  }
                  close();
                  ui.showToast("Usuário criado.");
                  await loadUsers(st.users.sector);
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

    function openAreasModal(user) {
      ui.openModal({
        title: "Áreas de " + (user.name || user.email || user.login),
        subtitle: "Vale no próximo clique da pessoa, sem precisar entrar de novo.",
        build: function (body, close) {
          var picker = areasPicker(user.sector, user.custom_tabs ? user.tabs : null);
          var error = el("p", { class: "field-hint field-error", role: "alert" });
          body.appendChild(field("Áreas em " + (SECTOR_LABELS[user.sector] || user.sector), picker.node));
          body.appendChild(error);
          body.appendChild(el("div", { class: "actions modal-actions" }, [
            el("button", {
              type: "button", class: "primary", text: "Salvar áreas",
              onClick: async function () {
                var res = await api("/api/users/" + encodeURIComponent(user.id) + "/tabs", {
                  method: "POST", body: { tabs: picker.value() },
                });
                if (!res.ok) {
                  error.textContent = message(res.data.error);
                  return;
                }
                close();
                ui.showToast("Áreas salvas.");
                await loadUsers(st.users.sector);
                ui.render();
              },
            }),
            el("button", { type: "button", class: "quiet", text: "Cancelar", onClick: close }),
          ]));
        },
      });
    }

    function openRemoveModal(user) {
      ui.openModal({
        title: "Excluir usuário",
        subtitle: (user.name || user.email) + " perde o acesso na hora e sai da lista.",
        build: function (body, close) {
          var error = el("p", { class: "field-hint field-error", role: "alert" });
          body.appendChild(el("p", { text: "O histórico do que a pessoa fez continua guardado, e o e-mail " + (user.email || "") + " não pode ser usado em outra conta." }));
          body.appendChild(error);
          body.appendChild(el("div", { class: "actions modal-actions" }, [
            el("button", {
              type: "button", class: "danger-solid", text: "Excluir",
              onClick: async function () {
                var res = await api("/api/users/" + encodeURIComponent(user.id) + "/remove", { method: "POST", body: {} });
                if (!res.ok) {
                  error.textContent = message(res.data.error);
                  return;
                }
                close();
                ui.showToast("Usuário excluído.");
                await loadUsers(st.users.sector);
                ui.render();
              },
            }),
            el("button", { type: "button", class: "quiet", text: "Cancelar", onClick: close }),
          ]));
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
                await loadUsers(st.users.sector);
                ui.render();
              },
            }),
            el("button", { type: "button", class: "quiet", text: "Cancelar", onClick: close }),
          ]));
        },
      });
    }

    // Tabela de usuários. sector vazio = todos os setores que a pessoa gerencia.
    function usersTable(body, sector) {
      if (st.users.error) {
        body.appendChild(errorLine(st.users.error));
      }
      if (!st.users.items || st.users.sector !== (sector || "")) {
        body.appendChild(el("p", { class: "muted", text: st.users.error ? "" : "Carregando…" }));
        return;
      }
      var sc = scope();
      if (!st.users.items.length) {
        body.appendChild(el("p", { class: "muted", text: "Nenhum usuário neste setor ainda." }));
        return;
      }
      var table = el("table", { class: "users-table" });
      table.appendChild(el("thead", null, [el("tr", null, [
        el("th", { text: "Pessoa" }), el("th", { text: "Setor" }), el("th", { text: "Função" }), el("th", { text: "Nível" }),
        el("th", { text: "Áreas" }), el("th", { text: "Situação" }), el("th", { text: "", "aria-label": "Ações" }),
      ])]));
      var tbody = el("tbody");
      st.users.items.forEach(function (user) {
        var me = user.id === who().identity;
        var editable = user.can_edit && !me;
        var path = "/api/users/" + encodeURIComponent(user.id);
        var sectorCell;
        var roleCell;
        var levelCell;
        if (editable) {
          var sectorSel = sectorSelect(user.sector, sc.sectors);
          sectorSel.disabled = user.level === "master" || sc.sectors.length <= 1;
          sectorSel.title = user.level === "master" ? "Master é sempre de Desenvolvimento" : "";
          sectorSel.addEventListener("change", function () {
            userAction(path + "/state", { sector: sectorSel.value }, "Setor alterado. As áreas voltaram ao padrão do setor novo.");
          });
          sectorCell = sectorSel;
          var roleSel = roleSelect(user.job_role);
          roleSel.addEventListener("change", function () {
            userAction(path + "/state", { job_role: roleSel.value }, "Função alterada. A pessoa precisa entrar de novo.");
          });
          roleCell = roleSel;
          var levelSel = levelSelect(user.level, sc.levels.filter(function (lv) {
            return lv !== "master" || user.sector === "desenvolvimento";
          }));
          levelSel.addEventListener("change", function () {
            userAction(path + "/level", { level: levelSel.value }, "Nível alterado.");
          });
          levelCell = levelSel;
        } else {
          sectorCell = el("span", { text: SECTOR_LABELS[user.sector] || user.sector || "—" });
          roleCell = el("span", { text: (JOB_ROLES.filter(function (r) { return r[0] === user.job_role; })[0] || ["", "—"])[1] });
          levelCell = el("span", { text: LEVEL_LABELS[user.level] || user.level });
        }
        var areas = [el("span", { class: "user-areas", text: areasText(user) })];
        if (editable && !seesAll(user.level, user.sector)) {
          areas.push(el("button", { type: "button", class: "quiet sm", text: "Editar", onClick: function () { openAreasModal(user); } }));
        }
        var actions = [];
        if (user.can_edit && user.local) {
          actions.push(el("button", { type: "button", class: "quiet sm", text: "Redefinir senha", onClick: function () { openResetModal(user); } }));
        }
        if (editable) {
          actions.push(el("button", {
            type: "button", class: "quiet sm", text: user.active ? "Desativar" : "Reativar",
            onClick: function () {
              userAction(path + "/state", { active: !user.active }, user.active ? "Conta desativada." : "Conta reativada.");
            },
          }));
          actions.push(el("button", { type: "button", class: "quiet sm danger", text: "Excluir", onClick: function () { openRemoveModal(user); } }));
        }
        tbody.appendChild(el("tr", { class: user.active ? "" : "row-off" }, [
          el("td", { "data-label": "Pessoa" }, [
            el("span", { class: "cell-strong", text: (user.name || user.login) + (me ? " (você)" : "") }),
            el("span", { class: "user-sub", text: user.local ? user.email : "GitHub · " + user.login }),
          ]),
          el("td", { "data-label": "Setor" }, [sectorCell]),
          el("td", { "data-label": "Função" }, [roleCell]),
          el("td", { "data-label": "Nível" }, [levelCell]),
          el("td", { "data-label": "Áreas", class: "cell-areas" }, areas),
          el("td", { "data-label": "Situação" }, [el("span", {
            class: "status " + (user.active ? (user.must_change ? "status-warn" : "status-ok") : "status-muted"),
            text: user.active ? (user.must_change ? "Senha provisória" : "Ativa") : "Desativada",
          })]),
          el("td", { class: "cell-actions" }, actions),
        ]));
      });
      table.appendChild(tbody);
      body.appendChild(el("div", { class: "table-wrap" }, [table]));
    }

    var USERS_NOTE = "Master vê e altera tudo e é sempre de Desenvolvimento. Admin de Desenvolvimento trabalha como dev e cria usuário e admin em qualquer setor; admin dos outros setores cria só usuário do próprio setor. Usuário vê só as áreas marcadas para ele.";

    function renderUsuarios(body, head) {
      if (!ui.managesUsers()) {
        body.appendChild(el("p", { class: "muted", text: "Só master e admin gerenciam usuários." }));
        return;
      }
      head.appendChild(el("button", { type: "button", class: "primary sm", text: "Novo usuário", onClick: function () { openUserModal(""); } }));
      usersTable(body, "");
      body.appendChild(el("p", { class: "setting-note", text: USERS_NOTE }));
    }

    // Aba Usuários de um setor: as pessoas daquele setor e "Novo usuário" já com o setor marcado.
    function renderUsuariosArea(root, sector) {
      var label = SECTOR_LABELS[sector] || sector;
      root.appendChild(ui.pageHeader(
        "Usuários · " + label,
        "Quem entra no Forge pelo setor " + label + ", o nível e as áreas de cada pessoa.",
        [el("button", { type: "button", class: "primary", text: "Novo usuário", onClick: function () { openUserModal(sector); } })],
      ));
      var card = el("section", { class: "card" });
      usersTable(card, sector);
      root.appendChild(card);
      root.appendChild(el("p", { class: "setting-note", text: USERS_NOTE }));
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
      if (tab === "usuarios" && ui.managesUsers()) {
        await loadUsers("");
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
      renderUsuariosArea: renderUsuariosArea,
      loadUsers: loadUsers,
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
        st.users.scope = null;
        st.access.data = null;
        st.task.detail = {};
        st.task.open = {};
        st.gh.pending = null;
      },
    };
  };
})(window);

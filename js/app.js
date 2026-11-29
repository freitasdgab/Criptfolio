/**
 * ============================================================================
 * CRIPTFOLIO — GESTÃO INTELIGENTE DE CRIPTOATIVOS (FRONT-END JS)
 * - Autenticação com JWT (Authorization: Bearer) e senha obrigatória
 * - Suporte a preços com até 10 casas decimais, lucro realizado e contingência CoinGecko
 * - Transações com data/hora retroativa opcional
 * - Metas integradas ao Simulador (3 cenários + Backtest DCA histórico real)
 * - 100% em Português (pt-BR)
 * ============================================================================
 */

const API_BASE = (() => {
  if (window.location.port === "8000") {
    return window.location.origin;
  }
  return "http://127.0.0.1:8000";
})();

const state = {
  token: localStorage.getItem("criptfolio_jwt_token") || "",
  autenticado: Boolean(localStorage.getItem("criptfolio_jwt_token")),
  usuarioId: Number(localStorage.getItem("criptfolio_usuario_id")) || 0,
  carteiraId: Number(localStorage.getItem("criptfolio_carteira_id")) || 0,
  preferenciaCarteiraLogin: "ultima",
  usuarios: [],
  carteiras: [],
  catalogoMoedas: [],
  resumoCarteira: null,
  dashboardUsuario: null,
  metas: [],
  moedasAcompanhadas: [],
  txModoInline: "quantidade",
  txModoModal: "quantidade",
  charts: {
    allocation: null,
    evolution: null,
    simulator: null,
  },
};

/* ==========================================================================
   FORMATADORES (Reais BRL, Preços de Moedas Baratas, Percentual, Quantidade)
   ========================================================================== */
const fmtBRL = (val) => {
  if (val === null || val === undefined || Number.isNaN(Number(val))) {
    return "Preço indisponível";
  }
  return new Intl.NumberFormat("pt-BR", {
    style: "currency",
    currency: "BRL",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Number(val));
};

const fmtPrecoUnitarioBRL = (val) => {
  if (val === null || val === undefined || Number.isNaN(Number(val))) {
    return "Preço indisponível";
  }
  const num = Number(val);
  if (Math.abs(num) > 0 && Math.abs(num) < 1) {
    return new Intl.NumberFormat("pt-BR", {
      style: "currency",
      currency: "BRL",
      minimumFractionDigits: 4,
      maximumFractionDigits: 10,
    }).format(num);
  }
  return fmtBRL(num);
};

const fmtCompactBRL = (val) => {
  const num = Number(val || 0);
  if (Math.abs(num) >= 1_000_000) {
    return `R$ ${(num / 1_000_000).toFixed(2).replace(".", ",")} mi`;
  }
  if (Math.abs(num) >= 10_000) {
    return `R$ ${(num / 1_000).toFixed(1).replace(".", ",")} mil`;
  }
  return fmtBRL(num);
};

const fmtPct = (val, showSign = true) => {
  if (val === null || val === undefined || Number.isNaN(Number(val))) {
    return "—";
  }
  const num = Number(val);
  const sign = showSign && num > 0 ? "+" : "";
  return `${sign}${num.toFixed(2).replace(".", ",")}%`;
};

const fmtQtd = (val) => {
  const num = Number(val || 0);
  if (num >= 1) return num.toLocaleString("pt-BR", { maximumFractionDigits: 4 });
  return num.toLocaleString("pt-BR", { maximumFractionDigits: 8 });
};

function showToast(message, isError = false) {
  const container = document.getElementById("toast-container");
  if (!container) return;
  const el = document.createElement("div");
  el.className = `toast-msg${isError ? " error" : ""}`;
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => {
    el.remove();
  }, 4500);
}

function limparSessaoLocal() {
  state.token = "";
  state.autenticado = false;
  state.usuarioId = 0;
  localStorage.removeItem("criptfolio_jwt_token");
  localStorage.removeItem("criptfolio_usuario_id");
  sessionStorage.removeItem("criptfolio_autenticado");
}

/* ==========================================================================
   COMUNICAÇÃO COM A API FASTAPI (COM CABEÇALHO AUTHORIZATION BEARER JWT)
   ========================================================================== */
async function apiFetch(endpoint, options = {}) {
  const url = `${API_BASE}${endpoint}`;
  const headers = {
    "Content-Type": "application/json",
    ...(options.headers || {}),
  };
  if (state.token) {
    headers["Authorization"] = `Bearer ${state.token}`;
  }
  const config = {
    ...options,
    headers,
  };
  const response = await fetch(url, config);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401 && !endpoint.includes("/usuarios/login")) {
      limparSessaoLocal();
      alternarTelaAutenticacao(false);
    }
    const msg = data.detail || `Erro HTTP ${response.status}`;
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return data;
}

/* ==========================================================================
   TELA DE ENTRADA (LOGIN E CADASTRO COM JWT)
   ========================================================================== */
function alternarTelaAutenticacao(mostrarPainel) {
  const authScreen = document.getElementById("auth-screen");
  const appShell = document.getElementById("app-shell");

  if (mostrarPainel) {
    authScreen?.classList.add("hidden");
    appShell?.classList.remove("hidden");
  } else {
    appShell?.classList.add("hidden");
    authScreen?.classList.remove("hidden");
  }
}

function setupAuthScreen() {
  const tabLogin = document.getElementById("tab-btn-login");
  const tabRegister = document.getElementById("tab-btn-register");
  const panelLogin = document.getElementById("panel-login");
  const panelRegister = document.getElementById("panel-register");

  const ativarAbaAuth = (modo) => {
    const isLogin = modo === "login";
    tabLogin?.classList.toggle("active", isLogin);
    tabLogin?.setAttribute("aria-selected", isLogin ? "true" : "false");
    tabRegister?.classList.toggle("active", !isLogin);
    tabRegister?.setAttribute("aria-selected", !isLogin ? "true" : "false");

    panelLogin?.classList.toggle("active", isLogin);
    panelRegister?.classList.toggle("active", !isLogin);
  };

  tabLogin?.addEventListener("click", () => ativarAbaAuth("login"));
  tabRegister?.addEventListener("click", () => ativarAbaAuth("register"));

  document.querySelectorAll("[data-toggle-pass]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-toggle-pass");
      const input = document.getElementById(targetId);
      if (!input) return;
      const isPassword = input.type === "password";
      input.type = isPassword ? "text" : "password";
      btn.textContent = isPassword ? "Ocultar" : "Mostrar";
    });
  });

  // Submissão de Login (e-mail + senha obrigatória)
  document.getElementById("form-auth-login")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const email = document.getElementById("login-email").value.trim();
    const senha = document.getElementById("login-password").value;

    try {
      const authData = await apiFetch("/usuarios/login", {
        method: "POST",
        body: JSON.stringify({ email, senha }),
      });

      await concluirEntradaUsuario(authData, `Bem-vindo, ${authData.usuario.nome}!`);
    } catch (err) {
      showToast(err.message, true);
    }
  });

  // Submissão de Cadastro
  document.getElementById("form-auth-register")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const nome = document.getElementById("reg-name").value.trim();
    const telefone = document.getElementById("reg-phone").value.trim() || null;
    const email = document.getElementById("reg-email").value.trim();
    const senha = document.getElementById("reg-password").value;

    try {
      const authData = await apiFetch("/usuarios", {
        method: "POST",
        body: JSON.stringify({
          nome,
          email,
          senha,
          telefone_whatsapp: telefone,
        }),
      });

      state.carteiraId = 0;
      await concluirEntradaUsuario(
        authData,
        `Conta criada com sucesso! Bem-vindo, ${authData.usuario.nome}.`
      );
    } catch (err) {
      showToast(err.message, true);
    }
  });

  // Botão Sair na Barra Lateral
  document.getElementById("btn-logout")?.addEventListener("click", () => {
    limparSessaoLocal();
    alternarTelaAutenticacao(false);
    showToast("Você saiu da conta.");
  });
}

async function concluirEntradaUsuario(authData, mensagemBoasVindas) {
  const usuario = authData.usuario || authData;
  const token = authData.access_token || state.token;

  state.token = token;
  state.usuarioId = usuario.id;
  state.autenticado = true;
  localStorage.setItem("criptfolio_jwt_token", token);
  localStorage.setItem("criptfolio_usuario_id", String(usuario.id));
  sessionStorage.setItem("criptfolio_autenticado", "true");

  atualizarCardUsuarioSidebar(usuario);
  alternarTelaAutenticacao(true);

  await carregarCatalogoMoedas();
  await recarregarDashboardCompleto(true);

  if (mensagemBoasVindas) {
    showToast(mensagemBoasVindas);
  }
}

/* ==========================================================================
   NAVEGAÇÃO ENTRE AS ABAS DO MENU LATERAL
   ========================================================================== */
function setupNavigation() {
  const buttons = document.querySelectorAll(".nav-btn[data-view]");
  const views = document.querySelectorAll(".view-section");

  const viewTitles = {
    overview: "Visão Geral do Patrimônio",
    transactions: "Registrar Compra e Venda",
    wallets: "Minhas Carteiras (Reais e Simuladas)",
    analytics: "Metas de Patrimônio",
    simulator: "Simulador de Aportes Mensais",
    alerts: "Resumo e Alertas no WhatsApp",
    market: "Cotações do Mercado em Tempo Real",
  };

  buttons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.view;
      buttons.forEach((b) => {
        b.classList.toggle("active", b === btn);
        b.setAttribute("aria-selected", b === btn ? "true" : "false");
      });
      views.forEach((v) => {
        v.classList.toggle("active", v.id === `view-${target}`);
      });

      const titleEl = document.getElementById("page-main-title");
      if (titleEl && viewTitles[target]) {
        titleEl.textContent = viewTitles[target];
      }

      if (target === "market") {
        carregarCotacoesMercado();
      } else if (target === "simulator") {
        executarSimulacaoAportes();
      } else if (target === "alerts") {
        carregarRadarEAlertas();
      }
    });
  });
}

/* ==========================================================================
   MODAL <DIALOG> DE NOVA ORDEM RÁPIDA
   ========================================================================== */
function setupDialogs() {
  if (!("closedBy" in HTMLDialogElement.prototype)) {
    const outside = (e, dialog) => {
      const r = dialog.getBoundingClientRect();
      return (
        e.clientX < r.left ||
        e.clientX > r.right ||
        e.clientY < r.top ||
        e.clientY > r.bottom
      );
    };
    for (const dialog of document.querySelectorAll('dialog[closedby="any"]')) {
      let pressedOutside = false;
      dialog.addEventListener("pointerdown", (e) => {
        pressedOutside = outside(e, dialog);
      });
      dialog.addEventListener("pointerup", (e) => {
        if (pressedOutside && outside(e, dialog)) dialog.close();
      });
    }
  }

  const modalTx = document.getElementById("modal-quick-tx");
  document.getElementById("btn-quick-transaction")?.addEventListener("click", () => {
    atualizarPrecoSugeridoModal();
    modalTx?.showModal();
  });
  document.getElementById("btn-close-tx-modal")?.addEventListener("click", () => modalTx?.close());
  document.getElementById("btn-cancel-tx-modal")?.addEventListener("click", () => modalTx?.close());

  document.getElementById("btn-new-wallet-top")?.addEventListener("click", () => {
    document.querySelector('.nav-btn[data-view="wallets"]')?.click();
    document.getElementById("wallet-nome")?.focus();
  });
}

/* ==========================================================================
   CATÁLOGO DE CRIPTOMOEDAS E COTAÇÕES SUGERIDAS
   ========================================================================== */
async function carregarCatalogoMoedas() {
  try {
    const catalogo = await apiFetch("/precos/catalogo");
    state.catalogoMoedas = catalogo;
  } catch {
    state.catalogoMoedas = [
      { moeda_id: "bitcoin", simbolo: "BTC", nome: "Bitcoin" },
      { moeda_id: "ethereum", simbolo: "ETH", nome: "Ethereum" },
      { moeda_id: "solana", simbolo: "SOL", nome: "Solana" },
      { moeda_id: "binancecoin", simbolo: "BNB", nome: "BNB" },
      { moeda_id: "ripple", simbolo: "XRP", nome: "XRP" },
      { moeda_id: "cardano", simbolo: "ADA", nome: "Cardano" },
      { moeda_id: "shiba-inu", simbolo: "SHIB", nome: "Shiba Inu" },
      { moeda_id: "pepe", simbolo: "PEPE", nome: "Pepe" },
    ];
  }

  const selects = [
    document.getElementById("tx-moeda-select"),
    document.getElementById("modal-tx-moeda"),
    document.getElementById("watch-coin-select"),
    document.getElementById("dca-moeda"),
  ];

  selects.forEach((sel) => {
    if (!sel) return;
    sel.innerHTML = state.catalogoMoedas
      .map(
        (m) =>
          `<option value="${m.moeda_id}" data-symbol="${m.simbolo}">${m.nome} (${m.simbolo})</option>`
      )
      .join("");
  });

  atualizarHintPrecoInline();
}

async function atualizarHintPrecoInline(forcarPreenchimentoPreco = false) {
  const txSelect = document.getElementById("tx-moeda-select");
  const hint = document.getElementById("tx-live-price-hint");
  if (!txSelect || !hint) return;
  const moedaId = txSelect.value || "bitcoin";
  const opt = txSelect.options[txSelect.selectedIndex];
  const sym = opt?.dataset.symbol || "BTC";
  const qtdSymEl = document.getElementById("tx-qtd-sym");
  if (qtdSymEl) qtdSymEl.textContent = sym;

  try {
    const dados = await apiFetch(`/precos/${moedaId}`);
    if (dados.preco_indisponivel || dados.preco_atual_brl === null) {
      hint.textContent = `Cotação (${dados.simbolo}): Preço indisponível na CoinGecko no momento.`;
      delete hint.dataset.livePrice;
      recalcularOrdem("inline");
      return;
    }
    const tagCont = dados.contingencia ? " [Dado de contingência]" : "";
    hint.textContent = `Cotação atual (${dados.simbolo}): ${fmtPrecoUnitarioBRL(dados.preco_atual_brl)} (24h: ${fmtPct(dados.variacao_24h_pct)})${tagCont}`;
    hint.dataset.livePrice = dados.preco_atual_brl;
    const precoInput = document.getElementById("tx-preco");
    if (precoInput && (!precoInput.value || forcarPreenchimentoPreco)) {
      precoInput.value = Number(dados.preco_atual_brl);
    }
    recalcularOrdem("inline");
  } catch {
    hint.textContent = "Cotação em tempo real indisponível no momento.";
    recalcularOrdem("inline");
  }
}

async function atualizarPrecoSugeridoModal() {
  const sel = document.getElementById("modal-tx-moeda");
  const inputPreco = document.getElementById("modal-tx-preco");
  if (!sel || !inputPreco) return;
  const opt = sel.options[sel.selectedIndex];
  const sym = opt?.dataset.symbol || (sel.value || "BTC").slice(0, 3).toUpperCase();
  const modalSymEl = document.getElementById("modal-tx-qtd-sym");
  if (modalSymEl) modalSymEl.textContent = sym;

  try {
    const dados = await apiFetch(`/precos/${sel.value || "bitcoin"}`);
    if (!dados.preco_indisponivel && dados.preco_atual_brl !== null) {
      inputPreco.value = Number(dados.preco_atual_brl);
    }
  } catch {
    // Mantém o valor digitado
  }
  recalcularOrdem("modal");
}

/* ==========================================================================
   CÁLCULO AUTOMÁTICO DE QUANTIDADE <-> VALOR EM R$ PELA COTAÇÃO DA MOEDA
   ========================================================================== */
function obterElementosOrdem(alvo) {
  const isModal = alvo === "modal";
  const selectMoeda = document.getElementById(isModal ? "modal-tx-moeda" : "tx-moeda-select");
  const opt = selectMoeda?.options[selectMoeda.selectedIndex];
  const simbolo =
    opt?.dataset.symbol ||
    (!isModal ? document.getElementById("tx-simbolo")?.value : "") ||
    "BTC";

  return {
    modo: isModal ? state.txModoModal : state.txModoInline,
    simbolo,
    inputTipo: document.getElementById(isModal ? "modal-tx-tipo" : "tx-tipo"),
    inputQtd: document.getElementById(isModal ? "modal-tx-quantidade" : "tx-quantidade"),
    inputValorBrl: document.getElementById(isModal ? "modal-tx-valor-brl" : "tx-valor-brl"),
    inputPreco: document.getElementById(isModal ? "modal-tx-preco" : "tx-preco"),
    inputTaxa: document.getElementById(isModal ? "modal-tx-taxa" : "tx-taxa"),
    summaryEl: document.getElementById(isModal ? "modal-tx-calc-summary" : "tx-calc-summary"),
    botoesModo: document.querySelectorAll(`.tx-mode-btn[data-tx-target="${alvo}"]`),
  };
}

function definirModoOrdem(alvo, novoModo) {
  if (alvo === "modal") {
    state.txModoModal = novoModo;
  } else {
    state.txModoInline = novoModo;
  }
  const els = obterElementosOrdem(alvo);
  els.botoesModo.forEach((btn) => {
    const ativo = btn.getAttribute("data-tx-mode") === novoModo;
    btn.classList.toggle("active", ativo);
    btn.setAttribute("aria-pressed", ativo ? "true" : "false");
  });

  if (els.inputQtd && els.inputValorBrl) {
    const modoValor = novoModo === "valor";
    els.inputQtd.classList.toggle("input-calculated", modoValor);
    els.inputValorBrl.classList.toggle("input-calculated", !modoValor);
  }
  recalcularOrdem(alvo, novoModo === "valor" ? "valor" : "quantidade");
}

function recalcularOrdem(alvo, origemAlterada = null) {
  const els = obterElementosOrdem(alvo);
  if (!els.inputQtd || !els.inputValorBrl || !els.inputPreco) return;

  const preco = Number(els.inputPreco.value || 0);
  const taxa = Number(els.inputTaxa?.value || 0);
  const tipo = els.inputTipo?.value || "compra";

  // Se o usuário digitou diretamente em um dos campos, sincroniza o modo e calcula o outro
  let direcao = origemAlterada || els.modo;
  if (origemAlterada === "preco") {
    direcao = els.modo;
  }

  let qtd = Number(els.inputQtd.value || 0);
  let valorBrl = Number(els.inputValorBrl.value || 0);

  if (preco > 0) {
    if (direcao === "valor") {
      if (valorBrl > 0) {
        qtd = Number((valorBrl / preco).toFixed(8));
        els.inputQtd.value = qtd > 0 ? String(qtd) : "";
      } else if (origemAlterada === "valor") {
        els.inputQtd.value = "";
        qtd = 0;
      }
    } else {
      if (qtd > 0) {
        valorBrl = Number((qtd * preco).toFixed(2));
        els.inputValorBrl.value = valorBrl > 0 ? valorBrl.toFixed(2) : "";
      } else if (origemAlterada === "quantidade") {
        els.inputValorBrl.value = "";
        valorBrl = 0;
      }
    }
  }

  if (!els.summaryEl) return;

  if (preco <= 0) {
    els.summaryEl.innerHTML = `Informe ou carregue a <strong>cotação da moeda (R$)</strong> para calcular automaticamente.`;
    return;
  }

  if (qtd > 0 && valorBrl > 0) {
    const totalComTaxa = tipo === "compra" ? valorBrl + taxa : Math.max(0, valorBrl - taxa);
    const txtTaxa = taxa > 0 ? ` (${tipo === "compra" ? "+ taxa" : "- taxa"} ${fmtBRL(taxa)} = <strong>${fmtBRL(totalComTaxa)}</strong>)` : "";
    if (els.modo === "valor") {
      els.summaryEl.innerHTML = `Com <strong>${fmtBRL(valorBrl)}</strong> na cotação de <strong>${fmtPrecoUnitarioBRL(preco)}</strong>, você ${tipo === "compra" ? "compra" : "vende"} <strong>${fmtQtd(qtd)} ${els.simbolo}</strong>${txtTaxa}.`;
    } else {
      els.summaryEl.innerHTML = `<strong>${fmtQtd(qtd)} ${els.simbolo}</strong> na cotação de <strong>${fmtPrecoUnitarioBRL(preco)}</strong> equivalem a <strong>${fmtBRL(valorBrl)}</strong>${txtTaxa}.`;
    }
  } else {
    els.summaryEl.textContent =
      els.modo === "valor"
        ? `Digite o valor em R$ que você ${tipo === "compra" ? "comprou" : "vendeu"} para calcular a quantidade de ${els.simbolo} pela cotação.`
        : `Digite a quantidade de ${els.simbolo} ou o valor em R$ para calcular automaticamente pela cotação.`;
  }
}

/* ==========================================================================
   DADOS DO USUÁRIO E CONSOLIDAÇÃO DO PAINEL
   ========================================================================== */
function atualizarCardUsuarioSidebar(usuario) {
  const initialsEl = document.getElementById("sidebar-user-initials");
  const nameEl = document.getElementById("sidebar-user-name");
  const emailEl = document.getElementById("sidebar-user-email");
  const phoneInput = document.getElementById("alert-phone");

  const partes = (usuario.nome || "IN").trim().split(/\s+/);
  const iniciais =
    partes.length > 1
      ? `${partes[0][0]}${partes[partes.length - 1][0]}`.toUpperCase()
      : partes[0].slice(0, 2).toUpperCase();

  if (initialsEl) initialsEl.textContent = iniciais;
  if (nameEl) nameEl.textContent = usuario.nome;
  if (emailEl) emailEl.textContent = usuario.email;
  if (phoneInput) phoneInput.value = usuario.telefone_whatsapp || "";
}

async function recarregarDashboardCompleto(aplicarPreferenciaLogin = false) {
  if (!state.usuarioId || !state.token) return;

  try {
    const [dashUsuario, metas, alertasData] = await Promise.all([
      apiFetch(`/dashboard/usuario/${state.usuarioId}`),
      apiFetch(`/metas/usuario/${state.usuarioId}`),
      apiFetch(`/alertas/moedas/usuario/${state.usuarioId}`),
    ]);

    state.dashboardUsuario = dashUsuario;
    state.metas = metas;
    state.moedasAcompanhadas = alertasData.moedas_acompanhadas || [];

    if (dashUsuario.usuario) {
      atualizarCardUsuarioSidebar(dashUsuario.usuario);
    }

    const carteirasResumos = dashUsuario.carteiras || [];
    state.carteiras = carteirasResumos.map((c) => c.carteira);

    if (aplicarPreferenciaLogin && carteirasResumos.length > 0) {
      if (state.preferenciaCarteiraLogin === "simulada") {
        const sim = carteirasResumos.find((c) => c.carteira.tipo === "simulada");
        if (sim) {
          state.carteiraId = sim.carteira.id;
        }
      } else if (state.preferenciaCarteiraLogin === "principal") {
        const real = carteirasResumos.find((c) => c.carteira.tipo === "real");
        if (real) state.carteiraId = real.carteira.id;
      }
    }

    let resumoAtivo = carteirasResumos.find((c) => c.carteira.id === state.carteiraId);
    if (!resumoAtivo && carteirasResumos.length > 0) {
      resumoAtivo = carteirasResumos[0];
      state.carteiraId = resumoAtivo.carteira.id;
    }
    localStorage.setItem("criptfolio_carteira_id", String(state.carteiraId));
    state.resumoCarteira = resumoAtivo || null;

    const walletSelector = document.getElementById("wallet-selector");
    if (walletSelector) {
      walletSelector.innerHTML = carteirasResumos
        .map((r) => {
          const c = r.carteira;
          const tag = c.tipo === "simulada" ? "Simulada" : "Real";
          return `<option value="${c.id}" ${c.id === state.carteiraId ? "selected" : ""}>${c.nome} (${tag})</option>`;
        })
        .join("");
    }

    const now = new Date();
    const timeStr = now.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
    const refreshEl = document.getElementById("last-refresh-time");
    if (refreshEl) refreshEl.textContent = timeStr;

    if (state.resumoCarteira) {
      const c = state.resumoCarteira.carteira;
      const badgeEl = document.getElementById("active-wallet-badge");
      if (badgeEl) {
        badgeEl.textContent = `${c.nome} (${c.tipo === "simulada" ? "Simulada" : "Real"})`;
      }

      renderizarVisaoGeral(state.resumoCarteira, state.metas);
      await carregarGraficoEvolucao(state.carteiraId);
      await carregarHistoricoTransacoes(state.carteiraId);
    }

    renderizarTabelaCarteiras(carteirasResumos);
    renderizarMetas(state.metas);
    renderizarMoedasAcompanhadas(state.moedasAcompanhadas);
  } catch (err) {
    showToast(`Erro ao carregar dados: ${err.message}`, true);
  }
}

/* ==========================================================================
   ABA 1: VISÃO GERAL (4 INDICADORES, ROSCA DE DISTRIBUIÇÃO E TABELA)
   ========================================================================== */
function renderizarVisaoGeral(resumo, metas) {
  const fin = resumo.resumo_financeiro;
  const cart = resumo.carteira;
  const ativos = resumo.ativos || [];

  const isPos = fin.lucro_prejuizo_total_brl >= 0;

  // 1. Patrimônio Atual
  const kpiPatrimonio = document.getElementById("kpi-patrimonio");
  const kpiTipo = document.getElementById("kpi-tipo-carteira");
  const kpiCaixa = document.getElementById("kpi-caixa-pill");
  if (kpiPatrimonio) kpiPatrimonio.textContent = fmtBRL(fin.patrimonio_total_brl);
  if (kpiTipo) {
    kpiTipo.className = `badge-pill ${cart.tipo === "simulada" ? "badge-neutral" : "badge-pos"}`;
    kpiTipo.textContent = cart.tipo === "simulada" ? "Carteira Simulada" : "Carteira Real";
  }
  if (kpiCaixa) {
    kpiCaixa.textContent =
      cart.tipo === "simulada"
        ? `Cripto: ${fmtBRL(fin.patrimonio_cripto_brl)} · Caixa: ${fmtBRL(cart.saldo_caixa_disponivel_brl)}`
        : `Em cripto: ${fmtBRL(fin.patrimonio_cripto_brl)}`;
  }

  // 2. Total Investido
  const kpiInvestido = document.getElementById("kpi-total-investido");
  const kpiOrdens = document.getElementById("kpi-ordens-pill");
  if (kpiInvestido) kpiInvestido.textContent = fmtBRL(fin.total_investido_brl);
  if (kpiOrdens) {
    kpiOrdens.textContent = `${fin.total_transacoes} ${fin.total_transacoes === 1 ? "operação" : "operações"}`;
  }

  // 3. Lucro / Prejuízo (Não Realizado + Realizado)
  const kpiRent = document.getElementById("kpi-rentabilidade");
  const kpiLucroPill = document.getElementById("kpi-lucro-brl-pill");
  if (kpiRent) {
    kpiRent.textContent = fmtPct(fin.lucro_prejuizo_total_pct);
    kpiRent.className = `kpi-value ${isPos ? "accent-green" : "accent-red"}`;
  }
  if (kpiLucroPill) {
    kpiLucroPill.className = `badge-pill ${isPos ? "badge-pos" : "badge-neg"}`;
    const realizadoTxt =
      fin.lucro_realizado_brl && Math.abs(fin.lucro_realizado_brl) > 0.001
        ? ` (Realizado: ${fmtBRL(fin.lucro_realizado_brl)})`
        : "";
    kpiLucroPill.textContent = `${isPos ? "+" : ""}${fmtBRL(fin.lucro_prejuizo_total_brl)}${realizadoTxt}`;
  }

  // 4. Composição e Meta
  const kpiAtivos = document.getElementById("kpi-qtd-ativos");
  const kpiMetaPill = document.getElementById("kpi-meta-pill");
  const kpiLider = document.getElementById("kpi-maior-posicao");

  if (kpiAtivos) {
    kpiAtivos.textContent = `${fin.quantidade_ativos} ${fin.quantidade_ativos === 1 ? "Moeda" : "Moedas"}`;
  }
  if (kpiMetaPill) {
    if (metas && metas.length > 0) {
      const m = metas[0];
      kpiMetaPill.textContent = `Meta: ${Number(m.percentual_progresso).toFixed(0)}%`;
    } else {
      kpiMetaPill.textContent = "Sem meta definida";
    }
  }
  if (kpiLider) {
    if (fin.possui_preco_indisponivel || fin.possui_dados_contingencia) {
      kpiLider.textContent = "⚠️ Há cotações em contingência/indisponíveis";
    } else {
      kpiLider.textContent =
        ativos.length > 0
          ? `Maior: ${ativos[0].simbolo} (${ativos[0].percentual_carteira.toFixed(0)}%)`
          : "Carteira vazia";
    }
  }

  renderizarGraficoDistribuicaoRosca(ativos);
  renderizarTabelaAtivosVisaoGeral(ativos, fin, resumo.posicoes_encerradas || []);
}

/* ==========================================================================
   GRÁFICO DE DISTRIBUIÇÃO EM ROSCA (POR MOEDA)
   ========================================================================== */
function renderizarGraficoDistribuicaoRosca(ativos) {
  const canvas = document.getElementById("chartAllocationDoughnut");
  const legendContainer = document.getElementById("allocation-legend-list");
  if (!canvas || typeof Chart === "undefined") return;

  const palette = ["#047857", "#10b981", "#34d399", "#0ea5e9", "#6366f1", "#f59e0b"];
  const ativosComValor = (ativos || []).filter(
    (a) => !a.preco_indisponivel && a.valor_atual_brl !== null
  );

  if (ativosComValor.length === 0) {
    if (legendContainer) {
      legendContainer.innerHTML = `<p style="font-size:0.82rem; color:var(--text-muted);">Você ainda não possui moedas com cotação ativa nesta carteira. Clique em <strong>+ Registrar Ordem</strong> para adicionar seu primeiro ativo.</p>`;
    }
    if (state.charts.allocation) {
      state.charts.allocation.destroy();
    }
    state.charts.allocation = new Chart(canvas, {
      type: "doughnut",
      data: {
        labels: ["Carteira Vazia"],
        datasets: [
          {
            data: [100],
            backgroundColor: ["#e2e8f0"],
            borderWidth: 0,
            cutout: "72%",
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false }, tooltip: { enabled: false } },
      },
    });
    return;
  }

  const labels = ativosComValor.map((a) => `${a.nome} (${a.simbolo})`);
  const valores = ativosComValor.map((a) => a.valor_atual_brl);
  const colors = ativosComValor.map((_, idx) => palette[idx % palette.length]);

  if (legendContainer) {
    legendContainer.innerHTML = ativosComValor
      .slice(0, 5)
      .map((a, idx) => {
        const cor = palette[idx % palette.length];
        return `
          <div class="allocation-item">
            <div class="allocation-item-left">
              <span class="allocation-color-dot" style="background-color:${cor};"></span>
              <span>${a.nome} (${a.simbolo})</span>
            </div>
            <div class="allocation-item-right">
              <span class="allocation-pct">${a.percentual_carteira.toFixed(1).replace(".", ",")}%</span>
              <span class="allocation-val">${fmtBRL(a.valor_atual_brl)}</span>
            </div>
          </div>
        `;
      })
      .join("");
  }

  if (state.charts.allocation) {
    state.charts.allocation.destroy();
  }

  state.charts.allocation = new Chart(canvas, {
    type: "doughnut",
    data: {
      labels,
      datasets: [
        {
          data: valores,
          backgroundColor: colors,
          borderColor: "#ffffff",
          borderWidth: 2,
          cutout: "68%",
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: (ctx) => ` ${ctx.label}: ${fmtBRL(ctx.parsed)}`,
          },
        },
      },
    },
  });
}

/* ==========================================================================
   GRÁFICO DE EVOLUÇÃO DO PATRIMÔNIO
   ========================================================================== */
async function carregarGraficoEvolucao(carteiraId) {
  const canvas = document.getElementById("chartEvolutionArea");
  if (!canvas || typeof Chart === "undefined") return;

  try {
    const evoData = await apiFetch(`/evolucao/carteira/${carteiraId}`);
    let pontos = evoData.historico || [];

    if (pontos.length === 1) {
      const unico = pontos[0];
      const baseInv = unico.total_investido_brl;
      const basePat = unico.valor_patrimonio_brl;
      pontos = [
        { data: "Início", valor_patrimonio_brl: baseInv, total_investido_brl: baseInv },
        { data: "Hoje", valor_patrimonio_brl: basePat, total_investido_brl: baseInv },
      ];
    }

    const labels = pontos.map((p) => p.data);
    const seriePatrimonio = pontos.map((p) => p.valor_patrimonio_brl);
    const serieInvestido = pontos.map((p) => p.total_investido_brl);

    if (state.charts.evolution) {
      state.charts.evolution.destroy();
    }

    const ctx = canvas.getContext("2d");
    const gradient = ctx.createLinearGradient(0, 0, 0, 250);
    gradient.addColorStop(0, "rgba(16, 185, 129, 0.38)");
    gradient.addColorStop(1, "rgba(16, 185, 129, 0.03)");

    state.charts.evolution = new Chart(canvas, {
      type: "line",
      data: {
        labels,
        datasets: [
          {
            label: "Patrimônio em Cripto (R$)",
            data: seriePatrimonio,
            borderColor: "#059669",
            backgroundColor: gradient,
            borderWidth: 2.5,
            pointBackgroundColor: "#047857",
            pointBorderColor: "#ffffff",
            pointBorderWidth: 2,
            pointRadius: 4,
            fill: true,
            tension: 0.3,
          },
          {
            label: "Total Investido (R$)",
            data: serieInvestido,
            borderColor: "#64748b",
            borderWidth: 1.8,
            borderDash: [6, 4],
            pointRadius: 0,
            fill: false,
            tension: 0.1,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {
            position: "top",
            labels: {
              usePointStyle: true,
              boxWidth: 8,
              font: { size: 11, family: "Inter" },
            },
          },
          tooltip: {
            callbacks: {
              label: (c) => `${c.dataset.label}: ${fmtBRL(c.parsed.y)}`,
            },
          },
        },
        scales: {
          x: {
            grid: { display: false },
            ticks: { font: { size: 11 } },
          },
          y: {
            grid: { color: "#edf2ef" },
            ticks: {
              font: { size: 10 },
              callback: (v) => fmtCompactBRL(v),
            },
          },
        },
      },
    });
  } catch {
    // Silencioso caso não haja dados
  }
}

/* ==========================================================================
   TABELA DE ATIVOS DA CARTEIRA (VISÃO GERAL)
   ========================================================================== */
function renderizarTabelaAtivosVisaoGeral(ativos, fin, posicoesEncerradas = []) {
  const tbody = document.getElementById("tbody-overview-assets");
  if (!tbody) return;

  if ((!ativos || ativos.length === 0) && (!posicoesEncerradas || posicoesEncerradas.length === 0)) {
    tbody.innerHTML = `
      <tr>
        <td colspan="7" style="text-align:center; padding:24px; color:var(--text-muted);">
          Nenhuma criptomoeda nesta carteira ainda. Clique em <strong>+ Registrar Ordem</strong> no topo para adicionar uma compra.
        </td>
      </tr>
    `;
  } else {
    const linhasAtivas = (ativos || []).map((a) => {
      const indisp = Boolean(a.preco_indisponivel) || a.preco_atual_brl === null;
      const isLucro = (a.lucro_prejuizo_brl || 0) >= 0;
      const is24hPos = (a.variacao_24h_pct || 0) >= 0;
      const badgeContingencia = indisp
        ? `<span class="badge-pill badge-neg" title="${a.aviso_preco || "Cotação indisponível"}">Preço indisponível</span>`
        : a.contingencia
        ? `<span class="badge-pill badge-neutral" title="${a.aviso_preco || "Cache de contingência"}">Contingência</span>`
        : "";
      const infoRealizado =
        a.lucro_realizado_brl && Math.abs(a.lucro_realizado_brl) > 0.001
          ? `<div style="font-size:0.7rem; color:var(--text-muted);">Realizado: ${fmtBRL(a.lucro_realizado_brl)}</div>`
          : "";

      return `
        <tr>
          <th scope="row">
            <div class="asset-cell">
              <span class="asset-dot ${isLucro ? "" : "negative"}"></span>
              <span>${a.nome}</span>
              <span class="asset-symbol-tag">${a.simbolo}</span>
              ${badgeContingencia}
            </div>
          </th>
          <td class="num">${fmtQtd(a.quantidade)}</td>
          <td class="num">${fmtPrecoUnitarioBRL(a.preco_medio_brl)}</td>
          <td class="num">${indisp ? `<span style="color:var(--neg-text); font-weight:600;">Preço indisponível</span>` : fmtPrecoUnitarioBRL(a.preco_atual_brl)}</td>
          <td class="num" style="font-weight:700; color:var(--text-primary);">${indisp ? "—" : fmtBRL(a.valor_atual_brl)}</td>
          <td class="num">
            ${
              indisp && (!a.lucro_realizado_brl || Math.abs(a.lucro_realizado_brl) < 0.001)
                ? `<span style="color:var(--text-muted);">Indisponível</span>`
                : `<span style="font-weight:700; color:${isLucro ? "var(--pos-text)" : "var(--neg-text)"};">
                    ${isLucro ? "+" : ""}${fmtBRL(a.lucro_prejuizo_brl)}
                  </span>
                  <div style="font-size:0.72rem; color:var(--text-muted);">${fmtPct(a.lucro_prejuizo_pct)}</div>`
            }
            ${infoRealizado}
          </td>
          <td class="num">
            ${
              a.variacao_24h_pct === null || a.variacao_24h_pct === undefined
                ? `<span class="badge-pill badge-neutral">—</span>`
                : `<span class="badge-pill ${is24hPos ? "badge-pos" : "badge-neg"}">
                    ${is24hPos ? "↑" : "↓"} ${fmtPct(a.variacao_24h_pct)}
                  </span>`
            }
          </td>
        </tr>
      `;
    });

    const linhasEncerradas = (posicoesEncerradas || [])
      .filter((p) => Math.abs(p.lucro_realizado_brl || 0) > 0.001)
      .map((p) => {
        const isPos = p.lucro_realizado_brl >= 0;
        return `
          <tr style="opacity:0.85;">
            <th scope="row">
              <div class="asset-cell">
                <span class="asset-dot ${isPos ? "" : "negative"}"></span>
                <span>${p.nome}</span>
                <span class="asset-symbol-tag">${p.simbolo}</span>
                <span class="badge-pill badge-neutral">Posição encerrada</span>
              </div>
            </th>
            <td class="num">0</td>
            <td class="num">—</td>
            <td class="num">—</td>
            <td class="num">R$ 0,00</td>
            <td class="num">
              <span style="font-weight:700; color:${isPos ? "var(--pos-text)" : "var(--neg-text)"};">
                ${isPos ? "+" : ""}${fmtBRL(p.lucro_realizado_brl)}
              </span>
              <div style="font-size:0.7rem; color:var(--text-muted);">Lucro realizado</div>
            </td>
            <td class="num">—</td>
          </tr>
        `;
      });

    tbody.innerHTML = [...linhasAtivas, ...linhasEncerradas].join("");
  }

  const isTotalPos = fin.lucro_prejuizo_total_brl >= 0;
  const elCount = document.getElementById("tfoot-assets-count");
  const elInv = document.getElementById("tfoot-invested-total");
  const elCur = document.getElementById("tfoot-current-total");
  const elBrl = document.getElementById("tfoot-profit-brl");
  const elPct = document.getElementById("tfoot-profit-pct");

  if (elCount) elCount.textContent = `${fin.quantidade_ativos} ${fin.quantidade_ativos === 1 ? "moeda" : "moedas"}`;
  if (elInv) elInv.textContent = `Investido: ${fmtBRL(fin.total_investido_brl)}`;
  if (elCur) elCur.textContent = fmtBRL(fin.patrimonio_cripto_brl);
  if (elBrl) {
    elBrl.textContent = `${isTotalPos ? "+" : ""}${fmtBRL(fin.lucro_prejuizo_total_brl)}`;
    elBrl.style.color = isTotalPos ? "var(--pos-text)" : "var(--neg-text)";
  }
  if (elPct) {
    elPct.innerHTML = `<span class="badge-pill ${isTotalPos ? "badge-pos" : "badge-neg"}">${fmtPct(fin.lucro_prejuizo_total_pct)}</span>`;
  }
}

/* ==========================================================================
   ABA 2: HISTÓRICO DE TRANSAÇÕES (COMPRA E VENDA)
   ========================================================================== */
async function carregarHistoricoTransacoes(carteiraId) {
  const tbody = document.getElementById("tbody-transactions-list");
  if (!tbody) return;

  try {
    const transacoes = await apiFetch(`/transacoes/carteira/${carteiraId}`);
    if (!transacoes.length) {
      tbody.innerHTML = `<tr><td colspan="6" style="text-align:center; padding:20px; color:var(--text-muted);">Nenhuma operação registrada nesta carteira.</td></tr>`;
      return;
    }

    tbody.innerHTML = transacoes
      .map((t) => {
        const isCompra = t.tipo === "compra";
        const dataFmt = new Date(t.data_transacao).toLocaleString("pt-BR", {
          day: "2-digit",
          month: "2-digit",
          year: "numeric",
          hour: "2-digit",
          minute: "2-digit",
        });
        return `
          <tr>
            <th scope="row">
              <div class="asset-cell">
                <span class="asset-dot ${isCompra ? "" : "negative"}"></span>
                <div>
                  <div>${t.simbolo} <span style="font-weight:400; color:var(--text-muted);">(${t.moeda_id})</span></div>
                  <div style="font-size:0.71rem; color:var(--text-light); font-weight:400;">${dataFmt}</div>
                </div>
              </div>
            </th>
            <td>
              <span class="badge-pill ${isCompra ? "badge-pos" : "badge-neg"}">
                ${isCompra ? "COMPRA" : "VENDA"}
              </span>
            </td>
            <td class="num">${fmtQtd(t.quantidade)}</td>
            <td class="num">${fmtPrecoUnitarioBRL(t.preco_unitario)}</td>
            <td class="num" style="font-weight:700;">${fmtBRL(t.valor_total)}</td>
            <td class="num">
              <button type="button" class="btn btn-danger-ghost" data-del-tx="${t.id}">
                Excluir
              </button>
            </td>
          </tr>
        `;
      })
      .join("");

    tbody.querySelectorAll("[data-del-tx]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const txId = btn.getAttribute("data-del-tx");
        try {
          await apiFetch(`/transacoes/${txId}`, { method: "DELETE" });
          showToast(`Operação #${txId} excluída.`);
          await recarregarDashboardCompleto();
        } catch (err) {
          showToast(err.message, true);
        }
      });
    });
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="6">Erro ao carregar operações: ${err.message}</td></tr>`;
  }
}

/* ==========================================================================
   ABA 3: MINHAS CARTEIRAS (REAIS E SIMULADAS)
   ========================================================================== */
function renderizarTabelaCarteiras(carteirasResumos) {
  const tbody = document.getElementById("tbody-wallets-overview");
  if (!tbody) return;

  if (!carteirasResumos.length) {
    tbody.innerHTML = `<tr><td colspan="6">Nenhuma carteira encontrada.</td></tr>`;
    return;
  }

  tbody.innerHTML = carteirasResumos
    .map((r) => {
      const c = r.carteira;
      const f = r.resumo_financeiro;
      const isPos = f.lucro_prejuizo_total_brl >= 0;
      const isAtiva = c.id === state.carteiraId;
      return `
        <tr>
          <th scope="row">
            <div class="asset-cell">
              <span class="asset-dot"></span>
              <span>${c.nome}</span>
              ${isAtiva ? `<span class="badge-pill badge-pos">EM USO</span>` : ""}
            </div>
          </th>
          <td>
            <span class="badge-pill ${c.tipo === "simulada" ? "badge-neutral" : "badge-pos"}">
              ${c.tipo === "simulada" ? "SIMULADA" : "REAL"}
            </span>
          </td>
          <td class="num">${fmtBRL(f.total_investido_brl)}</td>
          <td class="num" style="font-weight:700;">${fmtBRL(f.patrimonio_total_brl)}</td>
          <td class="num">
            <span class="badge-pill ${isPos ? "badge-pos" : "badge-neg"}">
              ${fmtBRL(f.lucro_prejuizo_total_brl)} (${fmtPct(f.lucro_prejuizo_total_pct)})
            </span>
          </td>
          <td class="num">
            <button type="button" class="btn btn-outline btn-sm" data-select-wallet="${c.id}">
              ${isAtiva ? "Carteira Atual" : "Abrir Carteira"}
            </button>
          </td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll("[data-select-wallet]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      state.carteiraId = Number(btn.getAttribute("data-select-wallet"));
      localStorage.setItem("criptfolio_carteira_id", String(state.carteiraId));
      await recarregarDashboardCompleto();
      document.querySelector('.nav-btn[data-view="overview"]')?.click();
      showToast("Carteira selecionada na Visão Geral.");
    });
  });
}

/* ==========================================================================
   ABA 4: METAS DE PATRIMÔNIO (COM APORTE MENSAL ATÉ O PRAZO + LINK P/ SIMULADOR)
   ========================================================================== */
function renderizarMetas(metas) {
  const container = document.getElementById("goals-list-container");
  if (!container) return;

  if (!metas || metas.length === 0) {
    container.innerHTML = `<p style="color:var(--text-muted); font-size:0.84rem;">Nenhuma meta cadastrada ainda. Use o formulário ao lado para definir seu objetivo de patrimônio.</p>`;
    return;
  }

  container.innerHTML = metas
    .map((m) => {
      const pct = Number(m.percentual_progresso || 0);
      const blocoAporteMensal =
        !m.concluida && m.aporte_mensal_necessario !== null && m.aporte_mensal_necessario !== undefined
          ? `
            <div style="margin-top:8px; padding-top:8px; border-top:1px dashed var(--border-subtle); display:flex; justify-content:space-between; align-items:center; gap:8px; font-size:0.76rem;">
              <span>Para atingir até o prazo (${m.meses_restantes} ${m.meses_restantes === 1 ? "mês" : "meses"}): <strong>${fmtBRL(m.aporte_mensal_necessario)}/mês</strong></span>
              <button
                type="button"
                class="btn btn-outline btn-sm"
                data-simular-meta="${m.id}"
                data-meta-atual="${m.patrimonio_atual}"
                data-meta-aporte="${m.aporte_mensal_necessario}"
                data-meta-meses="${m.meses_restantes}"
              >
                Simular como chegar na meta
              </button>
            </div>
          `
          : "";

      return `
        <div class="goal-card">
          <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
            <div>
              <h3 style="font-size:0.95rem; font-weight:700; color:var(--text-primary);">${m.titulo}</h3>
              <span style="font-size:0.73rem; color:var(--text-muted);">Data planejada: ${m.prazo || "Sem prazo fixo"}</span>
            </div>
            <button type="button" class="btn btn-danger-ghost" data-del-goal="${m.id}">Excluir</button>
          </div>

          <div class="goal-progress-bar">
            <div class="goal-progress-fill" style="width:${Math.min(100, pct)}%;"></div>
          </div>

          <div style="display:flex; justify-content:space-between; font-size:0.79rem; font-weight:600;">
            <span style="color:var(--emerald-700);">${pct.toFixed(1).replace(".", ",")}% alcançado</span>
            <span>Objetivo: ${fmtBRL(m.valor_alvo)}</span>
          </div>

          <div style="font-size:0.75rem; color:var(--text-secondary); display:flex; justify-content:space-between;">
            <span>Patrimônio em cripto: <strong>${fmtBRL(m.patrimonio_atual)}</strong></span>
            <span>${m.concluida ? "🎉 Meta concluída!" : `Faltam ${fmtBRL(m.valor_faltante)}`}</span>
          </div>
          ${blocoAporteMensal}
        </div>
      `;
    })
    .join("");

  container.querySelectorAll("[data-del-goal]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.getAttribute("data-del-goal");
      try {
        await apiFetch(`/metas/${id}`, { method: "DELETE" });
        showToast("Meta removida.");
        await recarregarDashboardCompleto();
      } catch (err) {
        showToast(err.message, true);
      }
    });
  });

  container.querySelectorAll("[data-simular-meta]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const atual = Number(btn.getAttribute("data-meta-atual") || 0);
      const aporte = Math.max(10, Number(btn.getAttribute("data-meta-aporte") || 500));
      const meses = Math.min(360, Math.max(1, Number(btn.getAttribute("data-meta-meses") || 24)));

      const inInicial = document.getElementById("sim-inicial");
      const inAporte = document.getElementById("sim-aporte");
      const inMeses = document.getElementById("sim-meses");

      if (inInicial) inInicial.value = atual.toFixed(2);
      if (inAporte) inAporte.value = aporte.toFixed(2);
      if (inMeses) inMeses.value = String(meses);

      document.querySelector('.nav-btn[data-view="simulator"]')?.click();
      await executarSimulacaoAportes();
      showToast("Simulador preenchido com os parâmetros da sua meta!");
    });
  });
}

/* ==========================================================================
   ABA 5: SIMULADOR DE APORTES (3 CENÁRIOS + DCA HISTÓRICO REAL)
   ========================================================================== */
async function executarSimulacaoAportes(e) {
  if (e) e.preventDefault();
  const valorInicial = Number(document.getElementById("sim-inicial")?.value || 0);
  const aporteMensal = Number(document.getElementById("sim-aporte")?.value || 500);
  const meses = Number(document.getElementById("sim-meses")?.value || 24);
  const taxa = Number(document.getElementById("sim-taxa")?.value || 1.5);

  try {
    const res = await apiFetch("/simulador/aportes", {
      method: "POST",
      body: JSON.stringify({
        valor_inicial: valorInicial,
        aporte_mensal: aporteMensal,
        meses,
        rentabilidade_mensal_pct: taxa,
      }),
    });

    const final = res.resultado_final;
    const cen = res.cenarios || {};
    const elAportado = document.getElementById("sim-res-aportado");
    const elFinal = document.getElementById("sim-res-final");
    const elJuros = document.getElementById("sim-res-juros");
    const elPess = document.getElementById("sim-res-pessimista");
    const elPessNote = document.getElementById("sim-res-pessimista-note");
    const elOtim = document.getElementById("sim-res-otimista");
    const elOtimNote = document.getElementById("sim-res-otimista-note");

    if (elAportado) elAportado.textContent = fmtBRL(final.total_aportado_brl);
    if (elFinal) elFinal.textContent = fmtBRL(final.montante_final_brl);
    if (elJuros) {
      elJuros.textContent = `${fmtPct(res.parametros.rentabilidade_mensal_pct)} a.m. (${fmtPct(final.ganho_percentual_sobre_aportes)})`;
    }
    if (elPess && cen.pessimista) {
      elPess.textContent = fmtBRL(cen.pessimista.montante_final_brl);
      if (elPessNote) {
        elPessNote.textContent = `Taxa: ${fmtPct(cen.pessimista.rentabilidade_mensal_pct)} a.m.`;
      }
    }
    if (elOtim && cen.otimista) {
      elOtim.textContent = fmtBRL(cen.otimista.montante_final_brl);
      if (elOtimNote) {
        elOtimNote.textContent = `Taxa: ${fmtPct(cen.otimista.rentabilidade_mensal_pct)} a.m.`;
      }
    }

    const canvas = document.getElementById("chartSimulatorProjection");
    if (!canvas || typeof Chart === "undefined") return;

    const serie = res.grafico_evolucao || [];
    const labels = serie.map((p) => `Mês ${p.mes}`);
    const patMod = serie.map((p) => p.patrimonio_moderado_brl ?? p.patrimonio_estimado_brl);
    const patPess = serie.map((p) => p.patrimonio_pessimista_brl ?? p.patrimonio_estimado_brl);
    const patOtim = serie.map((p) => p.patrimonio_otimista_brl ?? p.patrimonio_estimado_brl);
    const totAp = serie.map((p) => p.total_aportado_brl);

    if (state.charts.simulator) {
      state.charts.simulator.destroy();
    }

    state.charts.simulator = new Chart(canvas, {
      type: "line",
      data: {
        labels,
        datasets: [
          {
            label: "Cenário Otimista (R$)",
            data: patOtim,
            borderColor: "#10b981",
            borderWidth: 2,
            fill: false,
            tension: 0.25,
          },
          {
            label: "Cenário Moderado (R$)",
            data: patMod,
            borderColor: "#047857",
            backgroundColor: "rgba(16, 185, 129, 0.18)",
            fill: true,
            borderWidth: 2.5,
            tension: 0.25,
          },
          {
            label: "Cenário Pessimista (R$)",
            data: patPess,
            borderColor: "#f59e0b",
            borderWidth: 2,
            fill: false,
            tension: 0.25,
          },
          {
            label: "Total Aportado do Bolso (R$)",
            data: totAp,
            borderColor: "#64748b",
            borderDash: [5, 5],
            fill: false,
            borderWidth: 1.8,
            tension: 0.1,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { position: "top" },
          tooltip: {
            callbacks: {
              label: (c) => `${c.dataset.label}: ${fmtBRL(c.parsed.y)}`,
            },
          },
        },
        scales: {
          y: {
            ticks: { callback: (v) => fmtCompactBRL(v) },
          },
        },
      },
    });
  } catch (err) {
    showToast(`Erro na simulação: ${err.message}`, true);
  }
}

async function executarBacktestDcaHistorico(e) {
  if (e) e.preventDefault();
  const moedaId = document.getElementById("dca-moeda")?.value || "bitcoin";
  const aporte = Number(document.getElementById("dca-aporte")?.value || 100);
  const outEl = document.getElementById("dca-historico-resultado");
  if (!outEl) return;

  outEl.textContent = "Consultando histórico real de preços na CoinGecko...";
  try {
    const res = await apiFetch("/simulador/dca-historico", {
      method: "POST",
      body: JSON.stringify({
        moeda_id: moedaId,
        aporte_mensal: aporte,
        meses: 12,
      }),
    });
    const isPos = res.lucro_prejuizo_brl >= 0;
    outEl.innerHTML = `
      <strong>Resultado Real (${res.nome} - últimos ${res.meses} meses):</strong><br>
      Total aportado: <strong>${fmtBRL(res.total_aportado_brl)}</strong> ·
      Acumulado: <strong>${fmtQtd(res.quantidade_total_acumulada)} ${res.simbolo}</strong> (PM: ${fmtPrecoUnitarioBRL(res.preco_medio_compra_brl)})<br>
      Patrimônio hoje: <strong>${fmtBRL(res.patrimonio_final_real_brl)}</strong>
      (<span style="color:${isPos ? "var(--pos-text)" : "var(--neg-text)"}; font-weight:700;">${isPos ? "+" : ""}${fmtBRL(res.lucro_prejuizo_brl)} / ${fmtPct(res.lucro_prejuizo_pct)}</span>)
    `;
  } catch (err) {
    outEl.textContent = `Não foi possível simular o histórico real: ${err.message}`;
  }
}

/* ==========================================================================
   ABA 6: ALERTAS NO WHATSAPP
   ========================================================================== */
function renderizarMoedasAcompanhadas(lista) {
  const tbody = document.getElementById("tbody-watched-coins");
  if (!tbody) return;

  if (!lista || !lista.length) {
    tbody.innerHTML = `<tr><td colspan="5" style="text-align:center; padding:18px; color:var(--text-muted);">Nenhuma moeda acompanhada no momento.</td></tr>`;
    return;
  }

  tbody.innerHTML = lista
    .map((m) => {
      const indisp = Boolean(m.preco_indisponivel) || m.preco_atual_brl === null;
      const pos24 = (m.variacao_24h_pct || 0) >= 0;
      const pos7d = (m.variacao_7d_pct || 0) >= 0;
      return `
        <tr>
          <th scope="row">
            <div class="asset-cell">
              <span class="asset-dot ${pos7d ? "" : "negative"}"></span>
              <span>${m.nome}</span>
              <span class="asset-symbol-tag">${m.simbolo}</span>
              ${m.contingencia ? `<span class="badge-pill badge-neutral">Contingência</span>` : ""}
            </div>
          </th>
          <td class="num" style="font-weight:700;">${indisp ? "Preço indisponível" : fmtPrecoUnitarioBRL(m.preco_atual_brl)}</td>
          <td class="num">
            ${
              m.variacao_24h_pct === null || m.variacao_24h_pct === undefined
                ? "—"
                : `<span class="badge-pill ${pos24 ? "badge-pos" : "badge-neg"}">${fmtPct(m.variacao_24h_pct)}</span>`
            }
          </td>
          <td class="num">
            ${
              m.variacao_7d_pct === null || m.variacao_7d_pct === undefined
                ? "—"
                : `<span class="badge-pill ${pos7d ? "badge-pos" : "badge-neg"}">${fmtPct(m.variacao_7d_pct)}</span>`
            }
          </td>
          <td class="num">
            <button type="button" class="btn btn-danger-ghost" data-del-watch="${m.id}">Remover</button>
          </td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll("[data-del-watch]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.getAttribute("data-del-watch");
      try {
        await apiFetch(`/alertas/moedas/${id}`, { method: "DELETE" });
        showToast("Moeda removida do monitoramento.");
        await recarregarDashboardCompleto();
        await carregarRadarEAlertas();
      } catch (err) {
        showToast(err.message, true);
      }
    });
  });
}

async function carregarRadarEAlertas() {
  const previewEl = document.getElementById("whatsapp-report-preview");
  try {
    const rel = await apiFetch(`/alertas/relatorio-semanal/${state.usuarioId}`);
    if (previewEl) {
      previewEl.textContent = rel.mensagem_formatada || "Relatório gerado.";
    }
  } catch (err) {
    if (previewEl) {
      previewEl.textContent = `Não foi possível carregar a prévia: ${err.message}`;
    }
  }
}

/* ==========================================================================
   ABA 7: MERCADO E COTAÇÕES EM TEMPO REAL
   ========================================================================== */
async function carregarCotacoesMercado() {
  const tbody = document.getElementById("tbody-market-quotes");
  const statusInfo = document.getElementById("market-status-info");
  if (!tbody) return;

  try {
    const ids = state.catalogoMoedas.map((m) => m.moeda_id).join(",");
    const res = await apiFetch(`/precos?moedas=${encodeURIComponent(ids || "bitcoin,ethereum,solana")}`);
    const precos = res.precos || [];

    if (statusInfo) {
      if (res.possui_contingencia) {
        statusInfo.textContent = "⚠️ Algumas cotações estão indisponíveis ou em cache de contingência da CoinGecko.";
      } else {
        statusInfo.textContent = "Preços atualizados diretamente da CoinGecko em Reais (BRL).";
      }
    }

    tbody.innerHTML = precos
      .map((p) => {
        const indisp = Boolean(p.preco_indisponivel) || p.preco_atual_brl === null;
        const pos24 = (p.variacao_24h_pct || 0) >= 0;
        const pos7d = (p.variacao_7d_pct || 0) >= 0;
        const tagCont = indisp
          ? `<span class="badge-pill badge-neg">Indisponível</span>`
          : p.contingencia
          ? `<span class="badge-pill badge-neutral">Contingência</span>`
          : "";
        return `
          <tr>
            <th scope="row">
              <div class="asset-cell">
                <span class="asset-dot ${pos24 ? "" : "negative"}"></span>
                <span>${p.nome}</span>
                ${tagCont}
              </div>
            </th>
            <td><span class="asset-symbol-tag">${p.simbolo}</span></td>
            <td class="num" style="font-weight:700;">${indisp ? "Preço indisponível" : fmtPrecoUnitarioBRL(p.preco_atual_brl)}</td>
            <td class="num">
              ${
                p.variacao_24h_pct === null || p.variacao_24h_pct === undefined
                  ? "—"
                  : `<span class="badge-pill ${pos24 ? "badge-pos" : "badge-neg"}">${fmtPct(p.variacao_24h_pct)}</span>`
              }
            </td>
            <td class="num">
              ${
                p.variacao_7d_pct === null || p.variacao_7d_pct === undefined
                  ? "—"
                  : `<span class="badge-pill ${pos7d ? "badge-pos" : "badge-neg"}">${fmtPct(p.variacao_7d_pct)}</span>`
              }
            </td>
            <td class="num">
              <button type="button" class="btn btn-outline btn-sm" data-buy-coin="${p.moeda_id}" data-buy-price="${p.preco_atual_brl || ""}">
                Comprar ${p.simbolo}
              </button>
            </td>
          </tr>
        `;
      })
      .join("");

    tbody.querySelectorAll("[data-buy-coin]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const moedaId = btn.getAttribute("data-buy-coin");
        const preco = Number(btn.getAttribute("data-buy-price") || 0);
        const modalSel = document.getElementById("modal-tx-moeda");
        const modalPreco = document.getElementById("modal-tx-preco");
        if (modalSel) modalSel.value = moedaId;
        if (modalPreco && preco > 0) modalPreco.value = preco;
        document.getElementById("modal-quick-tx")?.showModal();
      });
    });
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="6">Erro ao consultar cotações: ${err.message}</td></tr>`;
  }
}

/* ==========================================================================
   EVENTOS DOS FORMULÁRIOS DO PAINEL
   ========================================================================== */
function setupEventHandlers() {
  const txSelect = document.getElementById("tx-moeda-select");
  txSelect?.addEventListener("change", () => {
    const opt = txSelect.options[txSelect.selectedIndex];
    const sym = opt?.dataset.symbol || "BTC";
    const symInput = document.getElementById("tx-simbolo");
    if (symInput) symInput.value = sym;
    atualizarHintPrecoInline(true);
  });

  document.getElementById("modal-tx-moeda")?.addEventListener("change", atualizarPrecoSugeridoModal);

  // Botões de alternância de modo: Por Quantidade vs Por Valor Comprado (R$)
  document.querySelectorAll(".tx-mode-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const alvo = btn.getAttribute("data-tx-target") || "inline";
      const modo = btn.getAttribute("data-tx-mode") || "quantidade";
      definirModoOrdem(alvo, modo);
      const els = obterElementosOrdem(alvo);
      if (modo === "valor") {
        els.inputValorBrl?.focus();
      } else {
        els.inputQtd?.focus();
      }
    });
  });

  // Sincronização em tempo real nos campos do formulário Inline
  document.getElementById("tx-quantidade")?.addEventListener("input", () => {
    if (state.txModoInline !== "quantidade") {
      definirModoOrdem("inline", "quantidade");
    } else {
      recalcularOrdem("inline", "quantidade");
    }
  });
  document.getElementById("tx-valor-brl")?.addEventListener("input", () => {
    if (state.txModoInline !== "valor") {
      definirModoOrdem("inline", "valor");
    } else {
      recalcularOrdem("inline", "valor");
    }
  });
  document.getElementById("tx-preco")?.addEventListener("input", () => recalcularOrdem("inline", "preco"));
  document.getElementById("tx-taxa")?.addEventListener("input", () => recalcularOrdem("inline", "preco"));
  document.getElementById("tx-tipo")?.addEventListener("change", () => recalcularOrdem("inline", "preco"));

  // Sincronização em tempo real nos campos do Modal
  document.getElementById("modal-tx-quantidade")?.addEventListener("input", () => {
    if (state.txModoModal !== "quantidade") {
      definirModoOrdem("modal", "quantidade");
    } else {
      recalcularOrdem("modal", "quantidade");
    }
  });
  document.getElementById("modal-tx-valor-brl")?.addEventListener("input", () => {
    if (state.txModoModal !== "valor") {
      definirModoOrdem("modal", "valor");
    } else {
      recalcularOrdem("modal", "valor");
    }
  });
  document.getElementById("modal-tx-preco")?.addEventListener("input", () => recalcularOrdem("modal", "preco"));
  document.getElementById("modal-tx-taxa")?.addEventListener("input", () => recalcularOrdem("modal", "preco"));
  document.getElementById("modal-tx-tipo")?.addEventListener("change", () => recalcularOrdem("modal", "preco"));

  const walletSelector = document.getElementById("wallet-selector");
  walletSelector?.addEventListener("change", async () => {
    state.carteiraId = Number(walletSelector.value);
    localStorage.setItem("criptfolio_carteira_id", String(state.carteiraId));
    await recarregarDashboardCompleto();
  });

  document.getElementById("btn-fill-live-price")?.addEventListener("click", async () => {
    await atualizarHintPrecoInline(true);
    const hint = document.getElementById("tx-live-price-hint");
    const precoInput = document.getElementById("tx-preco");
    if (hint?.dataset.livePrice && precoInput) {
      precoInput.value = Number(hint.dataset.livePrice);
      recalcularOrdem("inline", "preco");
    }
  });

  // Form Inline: Registrar Compra ou Venda (por quantidade ou por valor em R$)
  document.getElementById("form-inline-transaction")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    recalcularOrdem("inline");
    const moedaId = document.getElementById("tx-moeda-select").value;
    const simbolo = document.getElementById("tx-simbolo").value;
    const tipo = document.getElementById("tx-tipo").value;
    const quantidade = Number(document.getElementById("tx-quantidade").value || 0);
    const valorInvestidoBrl = Number(document.getElementById("tx-valor-brl")?.value || 0);
    const preco = Number(document.getElementById("tx-preco").value || 0);
    const taxa = Number(document.getElementById("tx-taxa").value || 0);
    const dataInput = document.getElementById("tx-data")?.value || null;

    try {
      await apiFetch("/transacoes", {
        method: "POST",
        body: JSON.stringify({
          carteira_id: state.carteiraId,
          moeda_id: moedaId,
          simbolo,
          tipo,
          quantidade: quantidade > 0 ? quantidade : null,
          valor_investido_brl: valorInvestidoBrl > 0 ? valorInvestidoBrl : null,
          preco_unitario: preco > 0 ? preco : null,
          taxa,
          data_transacao: dataInput || null,
        }),
      });
      showToast(`Operação de ${tipo.toUpperCase()} (${simbolo}) salva com sucesso!`);
      document.getElementById("tx-quantidade").value = "";
      if (document.getElementById("tx-valor-brl")) document.getElementById("tx-valor-brl").value = "";
      if (document.getElementById("tx-data")) document.getElementById("tx-data").value = "";
      recalcularOrdem("inline");
      await recarregarDashboardCompleto();
    } catch (err) {
      showToast(err.message, true);
    }
  });

  // Form Modal: Registrar Ordem Rápida
  document.getElementById("form-modal-transaction")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    recalcularOrdem("modal");
    const sel = document.getElementById("modal-tx-moeda");
    const moedaId = sel.value;
    const simbolo = sel.options[sel.selectedIndex]?.dataset.symbol || moedaId.slice(0, 3).toUpperCase();
    const tipo = document.getElementById("modal-tx-tipo").value;
    const quantidade = Number(document.getElementById("modal-tx-quantidade").value || 0);
    const valorInvestidoBrl = Number(document.getElementById("modal-tx-valor-brl")?.value || 0);
    const preco = Number(document.getElementById("modal-tx-preco").value || 0);
    const taxa = Number(document.getElementById("modal-tx-taxa").value || 0);
    const dataModal = document.getElementById("modal-tx-data")?.value || null;

    try {
      await apiFetch("/transacoes", {
        method: "POST",
        body: JSON.stringify({
          carteira_id: state.carteiraId,
          moeda_id: moedaId,
          simbolo,
          tipo,
          quantidade: quantidade > 0 ? quantidade : null,
          valor_investido_brl: valorInvestidoBrl > 0 ? valorInvestidoBrl : null,
          preco_unitario: preco > 0 ? preco : null,
          taxa,
          data_transacao: dataModal || null,
        }),
      });
      document.getElementById("modal-quick-tx")?.close();
      document.getElementById("modal-tx-quantidade").value = "";
      if (document.getElementById("modal-tx-valor-brl")) document.getElementById("modal-tx-valor-brl").value = "";
      if (document.getElementById("modal-tx-data")) document.getElementById("modal-tx-data").value = "";
      recalcularOrdem("modal");
      showToast(`Operação de ${tipo.toUpperCase()} (${simbolo}) registrada!`);
      await recarregarDashboardCompleto();
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("btn-snapshot-today")?.addEventListener("click", async () => {
    try {
      await apiFetch(`/evolucao/carteira/${state.carteiraId}/registrar`, { method: "POST" });
      showToast("Patrimônio de hoje salvo no histórico!");
      await carregarGraficoEvolucao(state.carteiraId);
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("form-create-goal")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const titulo = document.getElementById("goal-titulo").value;
    const valorAlvo = Number(document.getElementById("goal-valor").value);
    const prazo = document.getElementById("goal-prazo").value || null;

    try {
      await apiFetch("/metas", {
        method: "POST",
        body: JSON.stringify({
          usuario_id: state.usuarioId,
          titulo,
          valor_alvo: valorAlvo,
          prazo,
        }),
      });
      showToast("Nova meta de patrimônio salva!");
      e.target.reset();
      await recarregarDashboardCompleto();
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("form-create-wallet")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const nome = document.getElementById("wallet-nome").value;
    const tipo = document.getElementById("wallet-tipo").value;
    const saldoInicial = Number(document.getElementById("wallet-saldo").value || 0);

    try {
      const nova = await apiFetch("/carteiras", {
        method: "POST",
        body: JSON.stringify({
          usuario_id: state.usuarioId,
          nome,
          tipo,
          saldo_inicial: saldoInicial,
        }),
      });
      state.carteiraId = nova.id;
      localStorage.setItem("criptfolio_carteira_id", String(nova.id));
      showToast(`Carteira "${nova.nome}" criada e selecionada!`);
      e.target.reset();
      await recarregarDashboardCompleto();
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("form-simulator")?.addEventListener("submit", executarSimulacaoAportes);
  document.getElementById("form-dca-historico")?.addEventListener("submit", executarBacktestDcaHistorico);

  document.getElementById("form-update-phone")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const telefone = document.getElementById("alert-phone").value;
    try {
      await apiFetch(`/alertas/usuario/${state.usuarioId}/telefone`, {
        method: "PUT",
        body: JSON.stringify({ telefone_whatsapp: telefone }),
      });
      showToast("Número de WhatsApp salvo!");
      await carregarRadarEAlertas();
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("form-add-watched-coin")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const sel = document.getElementById("watch-coin-select");
    const moedaId = sel.value;
    const simbolo = sel.options[sel.selectedIndex]?.dataset.symbol || moedaId.slice(0, 3).toUpperCase();
    try {
      await apiFetch("/alertas/moedas", {
        method: "POST",
        body: JSON.stringify({
          usuario_id: state.usuarioId,
          moeda_id: moedaId,
          simbolo,
          notificar_whatsapp: true,
        }),
      });
      showToast(`${simbolo} adicionada ao monitoramento semanal!`);
      await recarregarDashboardCompleto();
      await carregarRadarEAlertas();
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("btn-test-whatsapp")?.addEventListener("click", async () => {
    try {
      const res = await apiFetch(`/alertas/enviar-teste/${state.usuarioId}`, { method: "POST" });
      if (res.envio?.enviado) {
        showToast(`Mensagem de teste enviada via ${res.envio.canal}!`);
      } else {
        showToast(res.envio?.observacao || "Envio externo não realizado (verifique chaves Twilio/Telegram no .env).", true);
      }
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("btn-send-weekly-report")?.addEventListener("click", async () => {
    try {
      const res = await apiFetch(`/alertas/disparar-relatorio/${state.usuarioId}`, { method: "POST" });
      if (res.envio?.enviado) {
        showToast(`Resumo semanal enviado via ${res.envio.canal}!`);
      } else {
        showToast(res.envio?.observacao || "Resumo gerado, mas envio externo não realizado (verifique .env).", true);
      }
      await carregarRadarEAlertas();
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("btn-refresh-quotes")?.addEventListener("click", async () => {
    await carregarCotacoesMercado();
    await recarregarDashboardCompleto();
    showToast("Preços atualizados com sucesso!");
  });
}

/* ==========================================================================
   INICIALIZAÇÃO
   ========================================================================== */
document.addEventListener("DOMContentLoaded", async () => {
  setupAuthScreen();
  setupNavigation();
  setupDialogs();
  setupEventHandlers();
  definirModoOrdem("inline", "quantidade");
  definirModoOrdem("modal", "quantidade");

  if (state.token && state.usuarioId > 0) {
    try {
      const me = await apiFetch("/usuarios/me");
      state.usuarioId = me.id;
      alternarTelaAutenticacao(true);
      await carregarCatalogoMoedas();
      await recarregarDashboardCompleto(false);
    } catch {
      limparSessaoLocal();
      alternarTelaAutenticacao(false);
    }
  } else {
    alternarTelaAutenticacao(false);
  }
});

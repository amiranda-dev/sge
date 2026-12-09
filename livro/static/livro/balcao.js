/* Balcão: o ESP32 publica o UID da etiqueta no broker MQTT; esta página assina o tópico
   (WebSocket) e envia a leitura ao servidor, que confere tudo antes de gravar. */
(function () {
  const raiz = document.getElementById("balcao");
  if (!raiz) return;

  const cfg = { broker: raiz.dataset.broker, topic: raiz.dataset.topic, url: raiz.dataset.url, depois: raiz.dataset.depois };
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  const $ = (id) => document.getElementById(id);
  const el = {
    aluno: $("aluno"), livroEmp: $("livro-emprestimo"), livroDev: $("livro-devolucao"),
    painelEmp: $("painel-emprestimo"), painelDev: $("painel-devolucao"),
    rfid: $("btn-rfid"), manual: $("btn-manual"), cancelar: $("btn-cancelar"),
    status: $("status"), spinner: $("spinner"), leitor: $("status-leitor"),
  };
  const TIMEOUT_MS = 30000;
  const ESPERA_ANTES_DE_VOLTAR_S = 4; // segundos que a confirmação fica no Balcão

  let modo = "emprestimo";
  let client = null;
  let esperando = null; // { resolve, reject, timer }
  let pronto = false;   // true só depois que o broker confirmou a assinatura do tópico

  function mostrar(msg, tipo = "") {
    el.status.textContent = msg;
    el.status.className = "fw-semibold mt-3 " + (tipo === "erro" ? "text-danger" : tipo === "ok" ? "text-success" : "");
  }
  function ocupado(sim) {
    el.spinner.classList.toggle("d-none", !sim);
    el.cancelar.classList.toggle("d-none", !sim);
    el.rfid.disabled = sim;
    el.manual.disabled = sim;
  }

  // ---------- MQTT ----------
  // A conexão com o broker público pode levar de 1 a 9 segundos. Por isso ela começa assim que
  // a página abre (enquanto o bibliotecário escolhe o aluno), e a tela mostra quando está pronta.
  // Antes de "pronto", uma leitura do ESP32 não chega à página (o broker não guarda leituras).
  function estadoLeitor(texto, cor) {
    if (!el.leitor) return;
    el.leitor.textContent = texto;
    el.leitor.className = "small fw-semibold " + cor;
  }

  function conectar() {
    if (client) return;
    if (typeof mqtt === "undefined") {
      estadoLeitor("Leitor indisponível (MQTT não carregou). Use a lista de livros.", "text-danger");
      return;
    }
    estadoLeitor("Conectando ao leitor…", "text-secondary");
    client = mqtt.connect(cfg.broker, { reconnectPeriod: 3000, connectTimeout: 8000 });
    client.on("connect", () => client.subscribe(cfg.topic, (erro) => {
      if (erro) { estadoLeitor("Falha ao assinar o tópico do leitor.", "text-danger"); return; }
      pronto = true;
      estadoLeitor("Leitor conectado ✔", "text-success");
      if (esperando) mostrar("Aproxime o livro da leitora… 📚"); // clicou antes de conectar: agora pode
    }));
    client.on("close", () => {
      if (pronto) estadoLeitor("Conexão com o leitor caiu. Reconectando…", "text-warning");
      pronto = false;
    });
    client.on("error", () => { if (!pronto) estadoLeitor("Sem conexão com o broker MQTT. Tentando de novo…", "text-danger"); });
    client.on("message", (_t, payload, packet) => {
      if (packet && packet.retain) return; // ignora leitura antiga guardada no broker
      if (!esperando) return;
      const uid = extrairUid(payload.toString());
      if (!uid) return;
      const { resolve, timer } = esperando;
      clearTimeout(timer);
      esperando = null;
      resolve(uid);
    });
  }

  function extrairUid(texto) {
    let bruto = texto.trim();
    try {
      const j = JSON.parse(bruto);
      bruto = String(j.tag ?? j.uid ?? j.idtag ?? bruto);
    } catch (_) { /* texto puro */ }
    bruto = bruto.replace(/^tag\s*:?\s*/i, "").replace(/[\s:\-]/g, "").toLowerCase();
    return /^[0-9a-f]{4,20}$/.test(bruto) ? bruto : null;
  }

  function aguardarLeitura() {
    return new Promise((resolve, reject) => {
      if (esperando) clearTimeout(esperando.timer);
      const timer = setTimeout(() => {
        esperando = null;
        reject(new Error("Tempo esgotado. Nenhuma etiqueta foi lida."));
      }, TIMEOUT_MS);
      esperando = { resolve, reject, timer };
    });
  }
  function cancelarEspera(motivo) {
    if (!esperando) return;
    clearTimeout(esperando.timer);
    const { reject } = esperando;
    esperando = null;
    reject(new Error(motivo));
  }

  // ---------- HTTP ----------
  async function registrar(corpo) {
    const r = await fetch(cfg.url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
      body: JSON.stringify({ acao: modo, ...corpo }),
    });
    const dados = await r.json().catch(() => ({}));
    if (!r.ok || !dados.ok) throw new Error(dados.erro || "Erro ao falar com o servidor.");
    return dados;
  }

  function dadosComuns() {
    if (modo === "emprestimo") {
      if (!el.aluno.value) throw new Error("Escolha o aluno primeiro.");
      return { usuario_id: el.aluno.value };
    }
    return {};
  }

  async function concluir(corpo) {
    const r = await registrar(corpo);
    // Deixa a confirmação na tela por alguns segundos (com contagem) e depois volta ao Painel,
    // onde a confirmação aparece de novo.
    const texto = "✔ " + r.mensagem + (r.aviso ? " ⚠ " + r.aviso : "");
    let falta = ESPERA_ANTES_DE_VOLTAR_S;
    const atualizar = () => mostrar(`${texto} Voltando ao Painel em ${falta} s…`, "ok");
    atualizar();
    const contagem = setInterval(() => {
      falta -= 1;
      if (falta > 0) { atualizar(); return; }
      clearInterval(contagem);
      location.assign(cfg.depois || location.href);
    }, 1000);
  }

  // ---------- Ações ----------
  async function porRfid() {
    try {
      const comuns = dadosComuns();
      conectar();
      if (!client) throw new Error("Leitor indisponível. Use a lista de livros.");
      ocupado(true);
      mostrar(pronto ? "Aproxime o livro da leitora… 📚" : "Aguarde, conectando ao leitor… não aproxime o livro ainda.");
      const uid = await aguardarLeitura();
      // Se um livro foi escolhido na lista, ele vai junto para o servidor conferir com a etiqueta.
      const escolhido = (modo === "emprestimo" ? el.livroEmp : el.livroDev).value;
      await concluir({ ...comuns, uid_livro: uid, ...(escolhido ? { livro_id: escolhido } : {}) });
    } catch (e) {
      mostrar(e.message, "erro");
      ocupado(false);
    }
  }

  async function porLista() {
    try {
      const comuns = dadosComuns();
      const livroId = (modo === "emprestimo" ? el.livroEmp : el.livroDev).value;
      if (!livroId) throw new Error("Escolha o livro na lista.");
      ocupado(true);
      mostrar("Registrando…");
      await concluir({ ...comuns, livro_id: livroId });
    } catch (e) {
      mostrar(e.message, "erro");
      ocupado(false);
    }
  }

  function trocarModo(novo) {
    cancelarEspera("Leitura cancelada.");
    modo = novo;
    el.painelEmp.classList.toggle("d-none", novo !== "emprestimo");
    el.painelDev.classList.toggle("d-none", novo !== "devolucao");
    document.querySelectorAll("[data-modo]").forEach((b) => {
      const ativo = b.dataset.modo === novo;
      b.classList.toggle("btn-primary", ativo);
      b.classList.toggle("btn-outline-primary", !ativo);
    });
    mostrar("");
    ocupado(false);
  }

  document.querySelectorAll("[data-modo]").forEach((b) => b.addEventListener("click", () => trocarModo(b.dataset.modo)));
  el.rfid.addEventListener("click", porRfid);
  el.manual.addEventListener("click", porLista);
  el.cancelar.addEventListener("click", () => cancelarEspera("Leitura cancelada."));

  conectar(); // já conecta ao abrir a página
})();

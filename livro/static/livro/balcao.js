/* Balcão: o ESP32 publica o UID da etiqueta no broker MQTT; esta página assina o tópico
   (WebSocket) e envia a leitura ao servidor, que confere tudo antes de gravar.
   A página escuta o leitor o tempo todo: no empréstimo, basta escolher o aluno e aproximar
   o livro; na devolução, basta aproximar o livro. O servidor descobre o livro pela etiqueta.
   Para um livro
   ainda sem etiqueta (ou quando precisar), o botão "Escolher na lista" mostra a lista. */
(function () {
  const raiz = document.getElementById("balcao");
  if (!raiz) return;

  const cfg = { broker: raiz.dataset.broker, topic: raiz.dataset.topic, url: raiz.dataset.url, depois: raiz.dataset.depois };
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  const $ = (id) => document.getElementById(id);
  const el = {
    aluno: $("aluno"), livroEmp: $("livro-emprestimo"), livroDev: $("livro-devolucao"),
    painelLista: $("painel-lista"), listaEmp: $("lista-emprestimo"), listaDev: $("lista-devolucao"),
    lista: $("btn-lista"), manual: $("btn-manual"),
    painelEmp: $("painel-emprestimo"), painelDev: $("painel-devolucao"),
    rfid: $("btn-rfid"), cancelar: $("btn-cancelar"),
    status: $("status"), spinner: $("spinner"), leitor: $("status-leitor"),
  };
  const ESPERA_ANTES_DE_VOLTAR_S = 4; // segundos que a confirmação fica no Balcão

  let modo = "emprestimo";
  let client = null;
  let pronto = false;   // true só depois que o broker confirmou a assinatura do tópico
  let aguardando = null; // timer do botão "Ler etiqueta do livro" (espera de 30 s)
  let travado = false;  // true enquanto registra (ou depois de registrar): ignora novas leituras

  function mostrar(msg, tipo = "") {
    el.status.textContent = msg;
    el.status.className = "fw-semibold mt-3 " + (tipo === "erro" ? "text-danger" : tipo === "ok" ? "text-success" : "");
  }
  function ocupado(sim) {
    el.spinner.classList.toggle("d-none", !sim);
    el.rfid.disabled = sim;
    el.manual.disabled = sim;
    if (!sim) pararEspera();
  }

  // Botão "Ler etiqueta do livro": deixa claro na tela que o sistema espera o livro (com
  // contagem de 30 s e opção de cancelar). A leitura em si funciona mesmo sem clicar nele.
  const ESPERA_LEITURA_MS = 30000;
  function pararEspera() {
    clearTimeout(aguardando);
    aguardando = null;
    el.cancelar.classList.add("d-none");
  }
  function lerEtiqueta() {
    if (travado) return;
    if (modo === "emprestimo" && !el.aluno.value) { mostrar("Escolha o aluno primeiro.", "erro"); return; }
    conectar();
    if (!client) { mostrar("Leitor indisponível. Use a lista de livros.", "erro"); return; }
    pararEspera();
    el.spinner.classList.remove("d-none");
    el.cancelar.classList.remove("d-none");
    mostrar(pronto ? "Aproxime o livro da leitora… 📚" : "Aguarde, conectando ao leitor… não aproxime o livro ainda.");
    aguardando = setTimeout(() => {
      pararEspera();
      el.spinner.classList.add("d-none");
      mostrar("Tempo esgotado. Nenhuma etiqueta foi lida.", "erro");
    }, ESPERA_LEITURA_MS);
  }
  function cancelarLeitura() {
    if (!aguardando) return;
    pararEspera();
    el.spinner.classList.add("d-none");
    mostrar("Leitura cancelada.");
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

  // Estado do ESP32: ele publica "online" (guardado no broker) no tópico <tópico>/status ao se
  // conectar, e deixa com o broker um "testamento" (Last Will) "offline", que o broker publica
  // sozinho se o ESP32 for desligado ou perder a internet (em cerca de 15 segundos).
  const topicoStatus = cfg.topic + "/status";
  let leitorLigado = null;   // null = ainda sem notícia do ESP32
  let timerNoticia = null;

  function mostrarEstadoLeitor() {
    if (!pronto) return;
    if (leitorLigado === true) estadoLeitor("Leitor ligado e conectado ✔", "text-success");
    else if (leitorLigado === false) estadoLeitor("Leitor desligado ou sem internet ✖ Ligue o ESP32 ou use a lista de livros.", "text-danger");
    else estadoLeitor("Sem notícia do leitor. Confira se o ESP32 está ligado (ou use a lista de livros).", "text-warning");
  }

  function conectar() {
    if (client) return;
    if (typeof mqtt === "undefined") {
      estadoLeitor("Leitor indisponível (MQTT não carregou). Use a lista de livros.", "text-danger");
      return;
    }
    estadoLeitor("Conectando ao leitor…", "text-secondary");
    client = mqtt.connect(cfg.broker, { reconnectPeriod: 3000, connectTimeout: 8000 });
    client.on("connect", () => client.subscribe([cfg.topic, topicoStatus], (erro) => {
      if (erro) { estadoLeitor("Falha ao assinar o tópico do leitor.", "text-danger"); return; }
      pronto = true;
      estadoLeitor("Verificando se o leitor está ligado…", "text-secondary");
      clearTimeout(timerNoticia);
      timerNoticia = setTimeout(mostrarEstadoLeitor, 4000); // o estado guardado chega em menos de 1 s
      if (aguardando) mostrar("Aproxime o livro da leitora… 📚"); // clicou antes de conectar: agora pode
    }));
    client.on("close", () => {
      if (pronto) estadoLeitor("Sem conexão com a internet. Reconectando…", "text-warning");
      pronto = false;
    });
    client.on("error", () => { if (!pronto) estadoLeitor("Sem conexão com o servidor de mensagens (MQTT). Tentando de novo…", "text-danger"); });
    client.on("message", (topico, payload, packet) => {
      if (topico === topicoStatus) {
        const t = payload.toString().trim().toLowerCase();
        leitorLigado = t === "online" ? true : t === "offline" ? false : leitorLigado;
        clearTimeout(timerNoticia);
        mostrarEstadoLeitor();
        return;
      }
      if (packet && packet.retain) return; // ignora leitura antiga guardada no broker
      const uid = extrairUid(payload.toString());
      if (uid) aoLerEtiqueta(uid);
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
  // Chamada a cada etiqueta lida. Não precisa clicar em nada nem escolher o livro.
  async function aoLerEtiqueta(uid) {
    if (travado) return;
    if (modo === "emprestimo" && !el.aluno.value) {
      mostrar("Etiqueta lida, mas falta escolher o aluno. Escolha o aluno e aproxime o livro de novo.", "erro");
      return;
    }
    travado = true;
    pararEspera();
    ocupado(true);
    mostrar("Etiqueta lida. Registrando…");
    try {
      // Se a lista está aberta e um livro foi escolhido nela, ele vai junto para o servidor
      // conferir com a etiqueta ("Livro errado!" se forem diferentes).
      const escolhido = listaAberta() ? livroDaLista().value : "";
      await concluir({ ...dadosComuns(), uid_livro: uid, ...(escolhido ? { livro_id: escolhido } : {}) });
    } catch (e) {
      mostrar(e.message, "erro");
      travado = false;
      ocupado(false);
    }
  }

  // ---------- Lista de livros (escondida até clicar em "Escolher na lista") ----------
  const listaAberta = () => !el.painelLista.classList.contains("d-none");
  const livroDaLista = () => (modo === "emprestimo" ? el.livroEmp : el.livroDev);
  function alternarLista() {
    const abrir = !listaAberta();
    el.painelLista.classList.toggle("d-none", !abrir);
    el.lista.setAttribute("aria-expanded", String(abrir));
    el.lista.textContent = abrir ? "✖ Fechar lista" : "📋 Escolher na lista";
    if (abrir) {
      const caixa = livroDaLista().parentElement.querySelector(".pesq-caixa input");
      if (caixa) caixa.focus();
    }
  }

  async function porLista() {
    if (travado) return;
    try {
      const comuns = dadosComuns();
      const livroId = livroDaLista().value;
      if (!livroId) throw new Error("Escolha o livro na lista.");
      travado = true;
      pararEspera();
      ocupado(true);
      mostrar("Registrando…");
      await concluir({ ...comuns, livro_id: livroId });
    } catch (e) {
      mostrar(e.message, "erro");
      travado = false;
      ocupado(false);
    }
  }

  function trocarModo(novo) {
    if (travado) return;
    cancelarLeitura();
    modo = novo;
    el.painelEmp.classList.toggle("d-none", novo !== "emprestimo");
    el.painelDev.classList.toggle("d-none", novo !== "devolucao");
    el.listaEmp.classList.toggle("d-none", novo !== "emprestimo");
    el.listaDev.classList.toggle("d-none", novo !== "devolucao");
    document.querySelectorAll("[data-modo]").forEach((b) => {
      const ativo = b.dataset.modo === novo;
      b.classList.toggle("btn-primary", ativo);
      b.classList.toggle("btn-outline-primary", !ativo);
    });
    mostrar("");
  }

  document.querySelectorAll("[data-modo]").forEach((b) => b.addEventListener("click", () => trocarModo(b.dataset.modo)));
  el.rfid.addEventListener("click", lerEtiqueta);
  el.lista.addEventListener("click", alternarLista);
  el.manual.addEventListener("click", porLista);
  el.cancelar.addEventListener("click", cancelarLeitura);
  el.aluno.addEventListener("change", () => mostrar(""));

  conectar(); // já conecta ao abrir a página
})();

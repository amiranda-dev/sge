/* VERSÃO QUE FALHOU (guardada só para comparação; NÃO é usada pelo site).
   Usava o leitor_mqtt.js e mostrava "Conectando…" sem pedir para esperar; ver LEIAME.md. */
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
  let modo = "emprestimo";
  let esperando = null;
  let tentativa = 0;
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
  const CORES = { pronto: "text-success", conectando: "text-secondary", erro: "text-danger", desligado: "text-secondary" };
  LeitorRFID.aoMudarStatus((estado, msg) => {
    el.leitor.textContent = msg;
    el.leitor.className = "small fw-semibold " + (CORES[estado] || "");
  });
  LeitorRFID.conectar(cfg.broker, cfg.topic);
  function aguardarLeitura() {
    return new Promise((resolve, reject) => {
      const pararDeOuvir = LeitorRFID.aoLer((uid) => { fim(); resolve(uid); });
      const timer = setTimeout(() => { fim(); reject(new Error("Tempo esgotado. Nenhuma etiqueta foi lida.")); }, TIMEOUT_MS);
      function fim() { clearTimeout(timer); pararDeOuvir(); esperando = null; }
      esperando = { cancelar: (motivo) => { fim(); reject(new Error(motivo)); } };
    });
  }
  function cancelarEspera(motivo) { tentativa++; if (esperando) esperando.cancelar(motivo); }
  async function registrar(corpo) {
    const r = await fetch(cfg.url, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRFToken": csrf }, body: JSON.stringify({ acao: modo, ...corpo }) });
    const dados = await r.json().catch(() => ({}));
    if (!r.ok || !dados.ok) throw new Error(dados.erro || "Erro ao falar com o servidor.");
    return dados;
  }
  function dadosComuns() {
    if (modo === "emprestimo") { if (!el.aluno.value) throw new Error("Escolha o aluno primeiro."); return { usuario_id: el.aluno.value }; }
    return {};
  }
  async function concluir(corpo) {
    const r = await registrar(corpo);
    mostrar(r.mensagem + (r.aviso ? " ⚠ " + r.aviso : ""), "ok");
    setTimeout(() => location.assign(cfg.depois || location.href), 1200);
  }
  async function porRfid() {
    const minha = ++tentativa;
    try {
      const comuns = dadosComuns();
      ocupado(true);
      mostrar("Conectando ao leitor…");
      await LeitorRFID.quandoPronto();
      if (minha !== tentativa) return;
      mostrar("Aproxime o livro da leitora… 📚");
      const uid = await aguardarLeitura();
      await concluir({ ...comuns, uid_livro: uid });
    } catch (e) {
      if (minha !== tentativa) return;
      mostrar(e.message, "erro");
      ocupado(false);
    }
  }
  el.rfid.addEventListener("click", porRfid);
})();

/* Botão "Ler etiqueta" do cadastro de livro: escuta o tópico MQTT onde o ESP32 publica
   o UID e preenche o campo Idtag automaticamente. */
(function () {
  const botao = document.getElementById("btn-ler-etiqueta");
  if (!botao) return;

  const campo = document.getElementById(botao.dataset.alvo);
  const status = document.getElementById("status-etiqueta");
  const TEXTO_BOTAO = botao.textContent;
  const TIMEOUT_MS = 30000;

  let client = null;
  let timer = null;
  let timerNoticia = null;

  function mostrar(msg, tipo) {
    status.textContent = msg;
    status.className = "small fw-semibold mt-1 " + (tipo === "erro" ? "text-danger" : tipo === "ok" ? "text-success" : "text-primary");
  }

  // Aceita "04a1b2...", "04:A1:B2...", "tag: 04a1..." ou JSON {"tag": "..."} / {"uid": "..."}.
  function extrairUid(texto) {
    let bruto = texto.trim();
    try {
      const j = JSON.parse(bruto);
      bruto = String(j.tag ?? j.uid ?? j.idtag ?? bruto);
    } catch (_) { /* texto puro */ }
    bruto = bruto.replace(/^tag\s*:?\s*/i, "").replace(/[\s:\-]/g, "").toLowerCase();
    return /^[0-9a-f]{4,20}$/.test(bruto) ? bruto : null;
  }

  function parar(msg, tipo) {
    clearTimeout(timer);
    clearTimeout(timerNoticia);
    if (client) { client.end(true); client = null; }
    botao.textContent = TEXTO_BOTAO;
    botao.classList.replace("btn-outline-danger", "btn-warning");
    if (msg !== undefined) mostrar(msg, tipo);
  }

  function iniciar() {
    if (typeof mqtt === "undefined") {
      mostrar("Não foi possível carregar o MQTT. Digite a etiqueta à mão.", "erro");
      return;
    }
    botao.textContent = "Cancelar leitura";
    botao.classList.replace("btn-warning", "btn-outline-danger");
    // A conexão leva de 1 a 9 s; antes dela, uma leitura do ESP32 se perde (o broker não guarda).
    mostrar("Aguarde, conectando ao leitor… não aproxime a etiqueta ainda.");

    // O ESP32 informa se está ligado no tópico <tópico>/status ("online"/"offline"; veja balcao.js).
    const topicoStatus = botao.dataset.topic + "/status";
    client = mqtt.connect(botao.dataset.broker, { reconnectPeriod: 3000, connectTimeout: 8000 });
    client.on("connect", () => client.subscribe([botao.dataset.topic, topicoStatus], (erro) => {
      if (erro) { parar("Falha ao assinar o tópico do leitor. Digite a etiqueta à mão.", "erro"); return; }
      mostrar("Verificando se o leitor está ligado…");
      clearTimeout(timerNoticia);
      timerNoticia = setTimeout(() => mostrar("Sem notícia do leitor. Confira se o ESP32 está ligado e aproxime a etiqueta, ou digite à mão."), 4000);
    }));
    client.on("error", () => mostrar("Sem conexão com o servidor de mensagens (MQTT). Tentando de novo… (ou digite a etiqueta à mão)", "erro"));
    client.on("message", (topico, payload, packet) => {
      if (topico === topicoStatus) {
        clearTimeout(timerNoticia);
        if (payload.toString().trim().toLowerCase() === "online") mostrar("Leitor ligado ✔ Aproxime a etiqueta do livro da leitora… 📚");
        else mostrar("O leitor está desligado ou sem internet. Ligue o ESP32 ou digite a etiqueta à mão.", "erro");
        return;
      }
      if (packet && packet.retain) return; // ignora leitura antiga guardada no broker
      const uid = extrairUid(payload.toString());
      if (!uid) return;
      campo.value = uid;
      campo.classList.add("is-valid");
      parar(`Etiqueta lida: ${uid}. Agora é só salvar.`, "ok");
    });
    timer = setTimeout(() => parar("Tempo esgotado. Nenhuma etiqueta foi lida.", "erro"), TIMEOUT_MS);
  }

  botao.addEventListener("click", () => (client ? parar("Leitura cancelada.", "") : iniciar()));
  campo.addEventListener("input", () => campo.classList.remove("is-valid"));
})();

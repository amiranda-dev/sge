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
      campo.classList.remove("is-invalid");
      parar(`Etiqueta lida: ${uid}. Conferindo se ela já está em outro livro…`);
      conferir(uid);
    });
    timer = setTimeout(() => parar("Tempo esgotado. Nenhuma etiqueta foi lida.", "erro"), TIMEOUT_MS);
  }

  // Pergunta ao servidor se a etiqueta já pertence a outro livro. Se pertencer, limpa o campo e
  // avisa qual é o livro. (Ao salvar, o formulário confere de novo; isto só avisa mais cedo.)
  async function conferir(uid) {
    const ok = () => {
      campo.classList.add("is-valid");
      mostrar(`Etiqueta lida: ${uid}. Agora é só salvar.`, "ok");
      // No cadastro de exemplares, o botão de salvar já fica pronto (é só apertar Enter).
      const proximo = document.getElementById("btn-salvar-proximo");
      if (proximo) proximo.focus();
    };
    if (!botao.dataset.conferir) return ok();
    try {
      const url = `${botao.dataset.conferir}?uid=${encodeURIComponent(uid)}&livro=${encodeURIComponent(botao.dataset.livro || "")}`;
      const r = await fetch(url, { headers: { Accept: "application/json" } });
      const d = await r.json();
      if (campo.value !== uid) return; // a pessoa já mudou o campo enquanto conferia
      if (d.ok && d.livre === false) {
        campo.value = "";
        campo.classList.remove("is-valid");
        campo.classList.add("is-invalid");
        mostrar(`Esta etiqueta já pertence ao livro “${d.livro}”. Use uma etiqueta nova neste livro. `, "erro");
        const link = document.createElement("a");
        link.href = d.url;
        link.textContent = "Ver o livro";
        status.append(link);
        return;
      }
    } catch (_) { /* sem resposta: o formulário confere ao salvar */ }
    ok();
  }

  botao.addEventListener("click", () => (client ? parar("Leitura cancelada.", "") : iniciar()));
  campo.addEventListener("input", () => campo.classList.remove("is-valid", "is-invalid"));
})();

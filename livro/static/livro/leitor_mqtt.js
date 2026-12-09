/* Conexão com o leitor RFID (ESP32) pelo broker MQTT, usada pelo Balcão e pelo cadastro de livros.

   Por que conectar ao abrir a página: a conexão leva de 1 a 3 segundos. Se ela só começasse no
   clique em "Ler etiqueta", a leitura feita logo em seguida chegaria antes de a página estar
   ouvindo o tópico e se perderia (sem retain, o broker não guarda leituras para quem chega depois). */
window.LeitorRFID = (function () {
  const PRAZO_CONEXAO_MS = 10000;

  let client = null;
  let pronto = false;            // conectado E com o tópico assinado
  const aoLerUid = new Set();    // funções chamadas a cada etiqueta lida
  const aoStatus = new Set();    // funções chamadas quando o estado da conexão muda
  let esperandoPronto = [];      // promessas aguardando a conexão ficar pronta
  let ultimo = { estado: "desligado", msg: "" };

  function avisar(estado, msg) {
    ultimo = { estado, msg };
    aoStatus.forEach((f) => f(estado, msg));
  }

  // Aceita "04a1b2...", "04:A1:B2...", "tag: 04a1..." ou JSON {"tag": "..."} / {"uid": "..."}.
  function extrairUid(texto) {
    let bruto = String(texto).trim();
    try {
      const j = JSON.parse(bruto);
      bruto = String(j.tag ?? j.uid ?? j.idtag ?? bruto);
    } catch (_) { /* texto puro */ }
    bruto = bruto.replace(/^tag\s*:?\s*/i, "").replace(/[\s:\-]/g, "").toLowerCase();
    return /^[0-9a-f]{4,20}$/.test(bruto) ? bruto : null;
  }

  function conectar(broker, topico) {
    if (client) return;
    if (typeof mqtt === "undefined") {
      avisar("erro", "Não foi possível carregar o leitor (biblioteca MQTT). Verifique a internet.");
      return;
    }
    avisar("conectando", "Conectando ao leitor…");
    client = mqtt.connect(broker, { reconnectPeriod: 3000, connectTimeout: 8000 });

    client.on("connect", () => {
      // Só fica "pronto" depois que o broker confirma a assinatura do tópico.
      client.subscribe(topico, { qos: 0 }, (erro) => {
        if (erro) { avisar("erro", "Falha ao assinar o tópico do leitor."); return; }
        pronto = true;
        avisar("pronto", "Leitor conectado ✔");
        esperandoPronto.splice(0).forEach((p) => p.resolve());
      });
    });
    client.on("close", () => {
      if (pronto) {
        pronto = false;
        avisar("conectando", "Conexão com o leitor caiu. Reconectando…");
      }
    });
    client.on("error", () => { if (!pronto) avisar("erro", "Sem conexão com o broker MQTT. Tentando de novo…"); });
    client.on("message", (_t, payload, packet) => {
      if (packet && packet.retain) return; // ignora leitura antiga guardada no broker
      const uid = extrairUid(payload.toString());
      if (uid) aoLerUid.forEach((f) => f(uid));
    });
  }

  /** Resolve quando o leitor está pronto; rejeita se não ficar pronto em 10 segundos. */
  function quandoPronto() {
    if (pronto) return Promise.resolve();
    if (!client) return Promise.reject(new Error("Leitor indisponível. Use a lista ou digite a etiqueta."));
    return new Promise((resolve, reject) => {
      const item = { resolve: () => { clearTimeout(timer); resolve(); } };
      const timer = setTimeout(() => {
        esperandoPronto = esperandoPronto.filter((p) => p !== item);
        reject(new Error("Não foi possível conectar ao leitor em 10 segundos. Verifique a internet."));
      }, PRAZO_CONEXAO_MS);
      esperandoPronto.push(item);
    });
  }

  return {
    conectar,
    quandoPronto,
    extrairUid,
    /** Registra uma função para cada UID lido. Devolve outra função que cancela o registro. */
    aoLer(f) { aoLerUid.add(f); return () => aoLerUid.delete(f); },
    /** Registra uma função para as mudanças de estado (já recebe o estado atual). */
    aoMudarStatus(f) { aoStatus.add(f); f(ultimo.estado, ultimo.msg); },
  };
})();

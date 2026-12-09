// Simulação: broker MQTT falso que demora 1,5 s para confirmar a assinatura.
const fs = require("fs");
const dir = (process.argv[2] || require("path").join(__dirname, "..", "livro", "static", "livro"));
const handlers = {};
let subscribeCb;
global.mqtt = { connect: () => ({
  on: (ev, f) => (handlers[ev] = f),
  subscribe: (_t, _o, cb) => { subscribeCb = cb; },
  end() {},
})};
global.window = global;
eval(fs.readFileSync(dir + "/leitor_mqtt.js", "utf8"));
const estados = [];
LeitorRFID.aoMudarStatus((e) => estados.push(e));
LeitorRFID.conectar("wss://x", "t");
const lidos = [];
LeitorRFID.aoLer((u) => lidos.push(u));

(async () => {
  handlers.connect();                       // conectou, mas assinatura ainda pendente
  const p = LeitorRFID.quandoPronto();      // bibliotecário clicou logo
  let pronto = false; p.then(() => (pronto = true));
  await new Promise((r) => setTimeout(r, 50));
  console.log("antes da assinatura, pronto =", pronto, "(esperado false)");
  subscribeCb(null);                        // broker confirmou
  await p;
  console.log("depois da assinatura, pronto =", pronto, "(esperado true)");
  handlers.message("t", Buffer.from('{"tag":"04:A1:B2:C3:D4:E5:F6"}'), {});
  handlers.message("t", Buffer.from("5687ebc2"), { retain: true }); // antiga: ignorar
  console.log("UIDs recebidos:", lidos, "(esperado ['04a1b2c3d4e5f6'])");
  console.log("estados:", estados.join(" -> "));
  // sem conexão: deve falhar em 10 s em vez de travar
  handlers.close(); 
  const t0 = Date.now();
  await LeitorRFID.quandoPronto().catch((e) => console.log("erro após", Math.round((Date.now()-t0)/1000), "s:", e.message));
})();

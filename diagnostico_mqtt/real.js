// Testa o leitor_mqtt.js (versão nova) contra o broker público real, como o navegador faz.
const fs = require("fs");
global.mqtt = require("mqtt");
global.window = global;
eval(fs.readFileSync((process.argv[2] || require("path").join(__dirname, "..", "livro", "static", "livro")) + "/leitor_mqtt.js", "utf8"));
const TOPICO = "sge/teste-diagnostico/" + Math.random().toString(16).slice(2);
const t0 = Date.now(); const ms = () => ((Date.now() - t0) / 1000).toFixed(1) + "s";
LeitorRFID.aoMudarStatus((e, m) => console.log(ms(), "status:", e, "-", m));
LeitorRFID.conectar("wss://broker.hivemq.com:8884/mqtt", TOPICO);
const esp = mqtt.connect("mqtt://broker.hivemq.com:1883"); // "ESP32"
(async () => {
  try { await LeitorRFID.quandoPronto(); console.log(ms(), "quandoPronto OK"); }
  catch (e) { console.log(ms(), "quandoPronto FALHOU:", e.message); process.exit(); }
  const lido = new Promise((r) => LeitorRFID.aoLer((u) => r(u)));
  await new Promise((r) => esp.connected ? r() : esp.on("connect", r));
  esp.publish(TOPICO, "04a1b2c3d4e5f6", { retain: false });
  const uid = await Promise.race([lido, new Promise((r) => setTimeout(() => r("NADA (5s)"), 5000))]);
  console.log(ms(), "UID recebido:", uid);
  process.exit();
})();

// Abre o HTML real do Balcão no jsdom, com mqtt.js real e broker real; o "ESP32" publica a etiqueta.
const fs = require("fs"); const { JSDOM } = require("jsdom"); const mqtt = require("mqtt");
const [versao, atrasoClique] = [process.argv[2], +process.argv[3]];
const DIR = require("path").join(__dirname, "..", "livro", "static", "livro") + "/";
const TOPICO = "sge/teste-diag/" + Math.random().toString(16).slice(2);
let html = fs.readFileSync(__dirname + "/balcao.html", "utf8").replace(/<script[\s\S]*?<\/script>/g, "")
  .replace(/data-topic="[^"]*"/, `data-topic="${TOPICO}"`)
  ;
const dom = new JSDOM(html, { runScripts: "outside-only", url: "http://localhost/balcao/" });
const w = dom.window; w.mqtt = mqtt;
let enviado = null;
w.fetch = async (_u, o) => { enviado = JSON.parse(o.body); return { ok: true, json: async () => ({ ok: true, mensagem: "registrado" }) }; };
w.location.assign = () => {};
const t0 = Date.now(); const ms = () => ((Date.now() - t0) / 1000).toFixed(1) + "s";
try {
  if (versao === "novo") w.eval(fs.readFileSync(DIR + "leitor_mqtt.js", "utf8") + "\n" + fs.readFileSync(__dirname + "/balcao_novo.js", "utf8"));
  else w.eval(fs.readFileSync(DIR + "balcao.js", "utf8"));
} catch (e) { console.log("ERRO AO CARREGAR:", e.message); }
const $ = (id) => w.document.getElementById(id);
const esp = mqtt.connect("mqtt://broker.hivemq.com:1883");
setTimeout(() => {
  $("aluno").selectedIndex = 1;               // escolhe um aluno
  $("btn-rfid").click(); console.log(ms(), "clicou em Ler etiqueta; status:", $("status").textContent);
  // bibliotecário aproxima o livro 1,5 s depois do clique e de novo aos 12 s
  for (const t of [1500, 12000]) setTimeout(() => { esp.publish(TOPICO, "5687ebc2"); console.log(ms(), "ESP32 publicou | status:", $("status").textContent, "| leitor:", ($("status-leitor")||{}).textContent); }, t);
}, atrasoClique);
setTimeout(() => { console.log(ms(), "FIM -> enviado ao servidor:", JSON.stringify(enviado), "| status:", $("status").textContent); process.exit(); }, atrasoClique + 16000);

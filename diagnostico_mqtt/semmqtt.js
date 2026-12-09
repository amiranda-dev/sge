const fs = require("fs"); const { JSDOM } = require("jsdom");
const html = fs.readFileSync(__dirname + "/balcao.html", "utf8").replace(/<script[\s\S]*?<\/script>/g, "");
const w = new JSDOM(html, { runScripts: "outside-only", url: "http://localhost/balcao/" }).window;
let enviado = null;
w.fetch = async (_u, o) => { enviado = JSON.parse(o.body); return { ok: true, json: async () => ({ ok: true, mensagem: "ok" }) }; };
w.eval(fs.readFileSync(require("path").join(__dirname, "..", "livro", "static", "livro") + "/" + "balcao.js", "utf8"));
const $ = (id) => w.document.getElementById(id);
console.log("leitor:", $("status-leitor").textContent);
$("aluno").selectedIndex = 1; $("btn-rfid").click();
setTimeout(() => {
  console.log("após Ler etiqueta:", $("status").textContent, "| botão travado?", $("btn-rfid").disabled);
  $("livro-emprestimo").selectedIndex = 1; $("btn-manual").click();
  setTimeout(() => { console.log("pela lista enviou:", JSON.stringify(enviado)); process.exit(); }, 200);
}, 100);

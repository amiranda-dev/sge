const mqtt = require("mqtt");
const t0 = Date.now();
const c = mqtt.connect("wss://broker.hivemq.com:8884/mqtt", { reconnectPeriod: 3000, connectTimeout: 8000 });
let tent = 0;
c.on("error", (e) => console.log("erro:", e.message));
c.on("close", () => tent++);
c.on("connect", () => c.subscribe("x/" + Math.random(), { qos: 0 }, () => {
  console.log(`pronto em ${((Date.now() - t0) / 1000).toFixed(1)}s (quedas antes: ${tent})`); process.exit();
}));
setTimeout(() => { console.log("não conectou em 30s"); process.exit(); }, 30000);

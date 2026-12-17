/*
  SGE - Leitor RFID da biblioteca (ESP32 DevKit V1 + MFRC522 + MQTT)

  O que faz:
    - Le o UID da etiqueta (4 ou 7 bytes) com o RC522.
    - Publica o UID em hexadecimal minusculo (ex.: 53549210760001) por MQTT.
    - O site (tela Balcao) escuta esse topico e identifica o livro.

  Bibliotecas (Gerenciador de Bibliotecas do Arduino IDE):
    - MFRC522   (autor: GithubCommunity)
    - PubSubClient (autor: Nick O'Leary)
  Placa: "ESP32 Dev Module"   |   Monitor Serial: 115200
*/

#include <SPI.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <MFRC522.h>

// ======================= CONFIGURE AQUI =======================
// Nome e senha do Wi-Fi ficam em segredos.h (fora do GitHub).
// Primeira vez: copie segredos.exemplo.h como segredos.h e preencha.
#include "segredos.h"

// Broker publico de teste (o mesmo usado pelo site, la na porta WebSocket 8884).
const char*    MQTT_SERVIDOR = "broker.hivemq.com";
const uint16_t MQTT_PORTA    = 1883;
// IMPORTANTE: precisa ser IGUAL ao MQTT_TOPIC do sge/settings.py.
// Como o broker e publico, troque por um nome so seu, por exemplo:
// "sge/biblioteca/ceti/alisson-7f3k/leitura"
const char*    MQTT_TOPICO   = "sge/biblioteca/ceti/leitura";

// DNS usado para achar o broker. Com 1, o leitor ignora o DNS do roteador e usa sempre o do
// Google: filtros como o 1.1.1.3 (Cloudflare "familia") bloqueiam o broker.hivemq.com.
// Se a rede so aceitar o DNS dela, coloque 0.
#define USA_DNS_FIXO 1
const IPAddress DNS_PRINCIPAL(8, 8, 8, 8);
const IPAddress DNS_RESERVA(8, 8, 4, 4);

// Ligue (1) ou desligue (0) cada peca opcional.
#define USA_BOTAO   0   // 1 = so le depois de apertar o botao (como no TCC)
#define USA_LEDS    0   // 1 = LED verde e vermelho
#define USA_BUZZER  1   // 1 = buzzer ATIVO apita ao ler
// ==============================================================

// Pinos
const uint8_t PIN_SS           = 5;    // RC522 SDA
const uint8_t PIN_RST          = 22;   // RC522 RST
// SCK = 18, MISO = 19, MOSI = 23 (SPI padrao do ESP32)
const uint8_t PIN_BOTAO        = 32;   // botao entre D32 e GND
const uint8_t PIN_LED_VERDE    = 25;
const uint8_t PIN_LED_VERMELHO = 26;
const uint8_t PIN_BUZZER       = 17;   // buzzer ativo: + no D17, - no GND

// Tempos
const unsigned long JANELA_LEITURA_MS      = 15000;  // tempo para ler apos apertar o botao
const unsigned long INTERVALO_MESMA_TAG_MS = 2000;   // evita ler a mesma etiqueta em dobro
const unsigned long TENTATIVA_REDE_MS      = 5000;   // intervalo entre tentativas de reconexao

MFRC522      rfid(PIN_SS, PIN_RST);
WiFiClient   wifiClient;
PubSubClient mqtt(wifiClient);

unsigned long armadoAte        = 0;
unsigned long ultimaTentativa  = 0;
unsigned long ultimaLeituraMs  = 0;
String        ultimaTag        = "";
String        topicoStatus     = "";   // <MQTT_TOPICO>/status: "online" ou "offline" (o site mostra)

// ---------- Buzzer ----------
void bip(uint8_t vezes, uint16_t ms = 120) {
#if USA_BUZZER
  for (uint8_t i = 0; i < vezes; i++) {
    digitalWrite(PIN_BUZZER, HIGH);
    delay(ms);
    digitalWrite(PIN_BUZZER, LOW);
    if (i < vezes - 1) delay(ms);
  }
#endif
}

// Bi-bip de leitor de mercado: curto + um pouco mais longo.
// Se o buzzer ficar fraco, ligue-o em 5V (VIN) com um transistor NPN
// comandado pelo D17 (base por resistor de 1k). O codigo nao muda.
void bipLeitura() {
  bip(1, 80);
  delay(60);
  bip(1, 140);
}

// ---------- LEDs ----------
void atualizarLeds(bool pronto) {
#if USA_LEDS
  bool online = (WiFi.status() == WL_CONNECTED) && mqtt.connected();
  digitalWrite(PIN_LED_VERDE, (pronto && online) ? HIGH : LOW);
  digitalWrite(PIN_LED_VERMELHO, online ? LOW : HIGH);
#endif
}

void piscarErro() {
#if USA_LEDS
  for (uint8_t i = 0; i < 3; i++) {
    digitalWrite(PIN_LED_VERMELHO, HIGH);
    delay(100);
    digitalWrite(PIN_LED_VERMELHO, LOW);
    delay(100);
  }
#endif
}

// ---------- Rede ----------
void conectarWifi() {
  if (WiFi.status() == WL_CONNECTED) return;
  Serial.print("Conectando ao Wi-Fi ");
  Serial.println(WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_SENHA);
}

void conectarMqtt() {
  if (WiFi.status() != WL_CONNECTED || mqtt.connected()) return;
#if USA_DNS_FIXO
  // Tem que ser aqui, com o Wi-Fi ja conectado: ao entrar na rede, o roteador troca o DNS pelo dele.
  if (!WiFi.setDNS(DNS_PRINCIPAL, DNS_RESERVA)) Serial.println("Aviso: nao foi possivel definir o DNS.");
#endif
  Serial.print("DNS em uso: ");
  Serial.println(WiFi.dnsIP());
  String id = "sge-esp32-" + String((uint32_t)ESP.getEfuseMac(), HEX);
  Serial.print("Conectando ao MQTT... ");
  // "Testamento" (Last Will): se o ESP32 cair (sem energia ou sem internet), o broker publica
  // "offline" sozinho no topico de status. Ao conectar, o proprio ESP32 publica "online".
  // As duas mensagens ficam guardadas (retain), entao o site sabe o estado assim que abre.
  if (mqtt.connect(id.c_str(), topicoStatus.c_str(), 0, true, "offline")) {
    mqtt.publish(topicoStatus.c_str(), "online", true);
    Serial.println("ok");
  } else {
    Serial.print("falhou, codigo ");
    Serial.println(mqtt.state());
  }
}

void garantirConexoes() {
  unsigned long agora = millis();
  if (agora - ultimaTentativa < TENTATIVA_REDE_MS) return;
  if (WiFi.status() != WL_CONNECTED) {
    ultimaTentativa = agora;
    conectarWifi();
  } else if (!mqtt.connected()) {
    ultimaTentativa = agora;
    conectarMqtt();
  }
}

// ---------- Botao ----------
void atualizarBotao() {
#if USA_BOTAO
  static bool anterior = HIGH;
  static unsigned long ultimaMudanca = 0;
  bool atual = digitalRead(PIN_BOTAO);
  if (atual != anterior && millis() - ultimaMudanca > 50) {
    ultimaMudanca = millis();
    anterior = atual;
    if (atual == LOW) {
      armadoAte = millis() + JANELA_LEITURA_MS;
      Serial.println("Botao apertado: aproxime a etiqueta do livro.");
      bip(1, 60);
    }
  }
#endif
}

// ---------- UID ----------
String uidParaHex(const MFRC522::Uid &u) {
  String s = "";
  for (byte i = 0; i < u.size; i++) {
    if (u.uidByte[i] < 0x10) s += "0";
    s += String(u.uidByte[i], HEX);
  }
  s.toLowerCase();
  return s;
}

// ---------- Setup ----------
void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println();
  Serial.println("SGE - leitor RFID da biblioteca");

#if USA_BUZZER
  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, LOW);
#endif
#if USA_LEDS
  pinMode(PIN_LED_VERDE, OUTPUT);
  pinMode(PIN_LED_VERMELHO, OUTPUT);
  digitalWrite(PIN_LED_VERDE, LOW);
  digitalWrite(PIN_LED_VERMELHO, HIGH);
#endif
#if USA_BOTAO
  pinMode(PIN_BOTAO, INPUT_PULLUP);
#endif

  SPI.begin();
  rfid.PCD_Init();
  byte versao = rfid.PCD_ReadRegister(MFRC522::VersionReg);
  Serial.print("RC522 versao: 0x");
  Serial.println(versao, HEX);
  if (versao == 0x00 || versao == 0xFF) {
    Serial.println("ERRO: RC522 nao respondeu. Confira os fios (SDA=5, SCK=18, MOSI=23, MISO=19, RST=22, 3V3, GND).");
    piscarErro();
    bip(3, 200);
  }

  mqtt.setServer(MQTT_SERVIDOR, MQTT_PORTA);
  mqtt.setKeepAlive(10);  // o broker percebe a queda em ~15 s e publica o "offline"
  topicoStatus = String(MQTT_TOPICO) + "/status";
  conectarWifi();

  unsigned long inicio = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - inicio < 20000) {
    delay(300);
    Serial.print(".");
  }
  Serial.println();
  if (WiFi.status() == WL_CONNECTED) {
    Serial.print("Wi-Fi conectado. IP: ");
    Serial.println(WiFi.localIP());
    conectarMqtt();
  } else {
    Serial.println("Wi-Fi nao conectou (vai tentar de novo).");
  }

  Serial.print("Topico MQTT: ");
  Serial.println(MQTT_TOPICO);
#if USA_BOTAO
  Serial.println("Modo botao: aperte o botao e aproxime a etiqueta.");
#else
  Serial.println("Modo continuo: aproxime a etiqueta.");
#endif
  bip(1, 80);
}

// ---------- Loop ----------
void loop() {
  garantirConexoes();
  mqtt.loop();
  atualizarBotao();

#if USA_BOTAO
  bool pronto = (long)(armadoAte - millis()) > 0;
#else
  bool pronto = true;
#endif
  atualizarLeds(pronto);
  if (!pronto) return;

  if (!rfid.PICC_IsNewCardPresent()) return;
  if (!rfid.PICC_ReadCardSerial()) return;

  String uid = uidParaHex(rfid.uid);
  rfid.PICC_HaltA();
  rfid.PCD_StopCrypto1();

  if (uid == ultimaTag && millis() - ultimaLeituraMs < INTERVALO_MESMA_TAG_MS) return;
  ultimaTag = uid;
  ultimaLeituraMs = millis();

  Serial.print("Tag: ");
  Serial.println(uid);

  // false = sem retain: o site so reage a leituras novas.
  if (mqtt.connected() && mqtt.publish(MQTT_TOPICO, uid.c_str(), false)) {
    Serial.println("Enviado por MQTT.");
    bipLeitura();
#if USA_BOTAO
    armadoAte = 0;  // uma leitura por aperto
#endif
  } else {
    Serial.println("ERRO: nao foi possivel enviar (sem Wi-Fi ou MQTT).");
    piscarErro();
    bip(2, 150);
  }
}
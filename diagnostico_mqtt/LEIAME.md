# Diagnóstico: leitura perdida no Balcão (MQTT)

Esta pasta guarda os scripts usados para descobrir por que, às vezes, o Balcão lia a etiqueta e não registrava o empréstimo.
**O site não usa nada daqui**: é só material de estudo e de apoio para o TCC.

## O problema

- **Sintoma 1 (original):** às vezes a primeira leitura não registrava; na segunda, registrava.
- **Sintoma 2 (depois da primeira correção):** o empréstimo pela etiqueta parecia ter parado de funcionar.

## A causa

1. **O broker público (HiveMQ) demora para conectar.** O `tempo.js` mediu de **1,2 s a mais de 8 s** para a página ficar pronta (conectada e com o tópico assinado).
2. **O broker não guarda leituras.** O ESP32 publica sem *retain* (de propósito, para o site só reagir a leituras novas). Por isso, se o ESP32 publica antes de a página ter assinado o tópico, a leitura se perde.
3. **Sintoma 1:** a página só conectava ao clicar em "Ler etiqueta". Se a conexão demorasse mais do que o tempo de aproximar o livro, a primeira leitura se perdia.
4. **Sintoma 2:** a versão `balcao_novo.js` passou a conectar ao abrir a página, mas:
   - depois de cada empréstimo o site vai para o Painel; ao voltar ao Balcão, a conexão começa do zero;
   - a tela mostrava "Conectando ao leitor…" sem dizer para esperar, e o livro aproximado nessa hora se perdia (o `node navegador.js novo 300` reproduz isso);
   - ela desistia em 10 s, pouco para um broker que às vezes leva 8 s.

## A solução (em `livro/static/livro/balcao.js`)

- A página conecta **ao abrir**, enquanto o bibliotecário escolhe o aluno.
- A linha **"Leitor RFID:"** mostra "Conectando…", depois **"Leitor conectado ✔"**, ou "Reconectando…" se a conexão cair.
- Se clicar antes de conectar, aparece **"Aguarde… não aproxime o livro ainda"**. Ao conectar, a mensagem muda para "Aproxime o livro".
- Um prazo só, de 30 s, como antes. Se o MQTT não carregar, a lista de livros continua funcionando.

## Os arquivos

| Arquivo | O que faz |
|---|---|
| `tempo.js` | Mede quanto tempo a conexão leva até ficar pronta (rode várias vezes). |
| `sim.js` | Testa o `leitor_mqtt.js` com um broker **falso** que demora a confirmar a assinatura. Não usa internet. |
| `real.js` | Testa o `leitor_mqtt.js` com o broker **real**: um "ESP32" falso publica uma etiqueta num tópico de teste. |
| `navegador.js` | Abre a página **real** do Balcão num navegador simulado (jsdom), com o broker real. Clica em "Ler etiqueta", e o "ESP32" publica 1,5 s e 12 s depois. Mostra o que foi enviado ao servidor. |
| `semmqtt.js` | Abre o Balcão **sem** a biblioteca MQTT, para conferir que nada trava e que a lista funciona. |
| `balcao_novo.js` | A versão que falhou, guardada só para comparação. |
| `gerar_balcao_html.py` | Gera o `balcao.html` usado pelo `navegador.js` e pelo `semmqtt.js`. |

Os testes com broker usam um **tópico de teste aleatório** e não interferem no tópico real da biblioteca. O `fetch` é falso, então **nada é gravado no banco**.

> O `sim.js` e o `real.js` usam o `livro/static/livro/leitor_mqtt.js`. Se esse arquivo for apagado, esses dois scripts param de funcionar (os outros continuam).

## Como rodar

Precisa do Node.js instalado. Na pasta do projeto (`biblioteca`):

```bash
cd diagnostico_mqtt
npm install                      # instala mqtt e jsdom (só na primeira vez)
node tempo.js                    # tempo de conexão
node sim.js                      # teste sem internet
node real.js                     # teste com o broker real

cd ..
python manage.py shell < diagnostico_mqtt/gerar_balcao_html.py
cd diagnostico_mqtt
node navegador.js atual 300      # versão atual, clique logo ao abrir a página
node navegador.js novo 300       # versão que falhou (reproduz o problema)
node navegador.js atual 10000    # versão atual, clique 10 s depois de abrir
node semmqtt.js                  # sem a biblioteca MQTT
```

O número no `navegador.js` é quantos milissegundos depois de abrir a página o "bibliotecário" clica.
A frase `Not implemented: navigation to another Document` é normal: é o jsdom avisando que a página tentou ir para o Painel.

> **Cuidado:** o `balcao.html` gerado tem nomes e e-mails de alunos. Não publique (ele já está no `.gitignore`) e apague quando terminar.

# Projeto TCC: Sistema de Biblioteca com RFID (SGE)

## Idioma e estilo
- Responda sempre em português do Brasil.
- Explique de forma simples, em passos curtos, para um estudante de graduação.
- Antes de editar vários arquivos, diga o que vai mudar.

## Sobre o projeto
- TCC de Engenharia de Computação: biblioteca do CETI Didácio Silva.
- Hardware: ESP32 DevKit V1 + leitor RFID MFRC522 (13,56 MHz) + display TFT 3.5" SPI.
- Etiquetas NTAG215 coladas nos livros (UID de 7 bytes). Chaveiro e cartão do kit são Mifare Classic 1K (UID de 4 bytes), usados só para teste.
- O ESP32 publica o UID da etiqueta por MQTT; o site em Django recebe a leitura.
- O ESP32 também publica "online" no tópico <MQTT_TOPIC>/status (retain) e deixa um Last Will "offline"; o Balcão e o "Ler etiqueta" mostram se o leitor está ligado. Firmware antigo (sem isso) aparece como "Sem notícia do leitor".

## Regras do fluxo (importante)
- O aluno NÃO usa cartão nem tag. Quem cria a conta do aluno é o bibliotecário (Painel → Alunos); o aluno entra com o e-mail e a senha inicial, escolhe o livro e leva ao bibliotecário. O "Criar conta" do login fica desligado (CADASTRO_PELO_ALUNO = False em sge/settings.py).
- Quem registra empréstimo e devolução é o bibliotecário, na tela Balcão, lendo a etiqueta do livro.
- Não existe autoatendimento.
- Prazo padrão de empréstimo: 7 dias (PRAZO_EMPRESTIMO_DIAS em sge/settings.py). Se cair em sábado, domingo ou feriado, vai para o próximo dia útil (livro/prazos.py; feriados extras em FERIADOS_EXTRAS). Vale até o fim do dia.
- O aluno pode renovar pelo site (Meus empréstimos) no máximo 4 vezes; livro atrasado não renova. A renovação só fica liberada a partir da véspera do prazo até o fim do último dia (RENOVACAO_LIBERA_DIAS_ANTES = 1 em sge/settings.py). Novo prazo = prazo atual + 7 dias (dia útil).
- Login: 5 senhas erradas para o mesmo e-mail bloqueiam o acesso por 15 minutos (usuarios/limite_login.py; vale também no /admin/). Senha nova definida pelo bibliotecário desfaz o bloqueio.
- O sistema envia e-mail ao aluno no cadastro, no empréstimo, na devolução, na renovação, no lembrete (1 dia antes e no dia), no atraso e quando a senha muda (troca pelo próprio aluno ou senha nova definida pelo bibliotecário; o e-mail diz para procurar o bibliotecário se não foi ele).

## Estrutura do código
- sge/: configurações do Django (settings.py, urls.py).
- usuarios/: modelo de usuário (login por e-mail), cadastro e login.
- livro/: livros, categorias, empréstimos, Balcão (views, API, e-mails) e o comando enviar_lembretes.
- templates/ e livro/static/livro/balcao.js: telas e leitura MQTT no navegador.
- api/index.py e vercel.json: publicação na Vercel (banco Neon pela DATABASE_URL, capas no Cloudinary pela CLOUDINARY_URL, lembretes pelo Vercel Cron em /tarefas/lembretes/ com CRON_SECRET). Sem essas variáveis, tudo roda local como antes.

## Comandos úteis
- Rodar o site: python manage.py runserver
- Aplicar migrações: python manage.py migrate
- Criar administrador: python manage.py createsuperuser
- Rodar os testes: python manage.py test
- Reduzir capas antigas: python manage.py otimizar_capas (simula; --aplicar grava; as novas já são reduzidas ao salvar)
- Levar as capas para a nuvem (uma vez): python manage.py enviar_capas_para_nuvem (simula; --aplicar envia)
- Enviar lembretes: python manage.py enviar_lembretes (rodar 1 vez por dia; no Windows, agendar o lembretes.bat)

## Cuidados
- Alimentar o RC522 e o display sempre em 3V3, nunca em 5V.
- Deixar o pino SDO (MISO) do display desconectado, porque o RC522 divide o barramento SPI.
- Não apagar arquivos nem mexer em db.sqlite3 sem avisar antes.
- Não colocar senhas no código; usar variáveis de ambiente (EMAIL_HOST_USER, EMAIL_HOST_PASSWORD).
- Depois de mudar código, rodar os testes.
Leia também o arquivo CONTEXTO_TCC.md para o contexto completo do projeto.
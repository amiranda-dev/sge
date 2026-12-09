# SGE – Sistema de Gerenciamento de Bibliotecas (Django)

Site da biblioteca do protótipo ESP32 + MFRC522 + MQTT. **O bibliotecário gerencia empréstimos e
devoluções**; o aluno se cadastra, consulta o acervo, escolhe o livro e o leva ao balcão.

## Rodar
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser                        # e-mail, nome e senha do administrador
python manage.py runserver
```
Aluno: http://127.0.0.1:8000/ · Bibliotecário: http://127.0.0.1:8000/admin/ e http://127.0.0.1:8000/balcao/

> **Atualizando de uma versão anterior:** copie os arquivos por cima e rode `python manage.py migrate`
> (há uma migração nova, `0003`, com o prazo de devolução). Seus livros e usuários são mantidos.

## Perfis
| Perfil | Como é criado | Pode |
|---|---|---|
| Aluno | Tela **Cadastre-se** | Ver acervo, ver os próprios empréstimos (com data de devolução) e avaliar livros devolvidos |
| Bibliotecário | No admin: marque **Membro da equipe** e adicione ao grupo **Bibliotecário** | Tudo do aluno, mais: cadastrar livros/usuários/categorias, **Balcão** (empréstimo e devolução) e ver todos os empréstimos |

O grupo **Bibliotecário** é criado sozinho no `migrate`. O aluno **não precisa de cartão RFID**.

## Fluxo no balcão
1. O aluno escolhe o livro no site e o leva ao bibliotecário.
2. O bibliotecário abre **Menu › Balcão**, escolhe o aluno e **aproxima a etiqueta do livro** da leitora
   (ou, enquanto o livro não tem etiqueta, escolhe o livro na lista e clica em *Confirmar*).
3. O sistema grava o empréstimo com o prazo (padrão: 7 dias) e **envia e-mail ao aluno** com a data de devolução.
4. Na devolução: aba **Devolução**, aproxime a etiqueta do livro (ou escolha na lista). O livro volta a ficar disponível.

Registrar pela lista não exige RFID, mas perde a conferência física da etiqueta. Use a leitora sempre que o livro já tiver etiqueta.

## E-mails
- **Cadastro:** boas-vindas ao aluno que se cadastra.
- **Empréstimo:** livro, data do empréstimo e data de devolução.
- **Lembrete:** no dia anterior ao prazo (e no próprio dia, se não saiu antes).
- **Atraso:** quando o prazo passou.

Cada aviso sai **uma vez** por empréstimo. Se o e-mail falhar, o empréstimo continua registrado e o balcão avisa.

**Sem configurar nada**, os e-mails aparecem no terminal do `runserver` (bom para testar). Para enviar de verdade (Gmail):
```bash
# Linux/Mac                                   # Windows (PowerShell)
export EMAIL_HOST_USER="biblioteca@gmail.com"   $env:EMAIL_HOST_USER="biblioteca@gmail.com"
export EMAIL_HOST_PASSWORD="senha-de-app"       $env:EMAIL_HOST_PASSWORD="senha-de-app"
```
Use uma **senha de app** do Google (exige verificação em duas etapas), nunca a senha normal da conta.
Outro provedor: defina também `EMAIL_HOST` e `EMAIL_PORT`.

**Lembretes e avisos de atraso** são enviados por um comando que deve rodar **uma vez por dia**:
```bash
python manage.py enviar_lembretes
```
Agende no *Agendador de Tarefas* do Windows ou no `cron` do Linux. O comando não envia nada sozinho se ninguém o executar.
O prazo padrão está em `sge/settings.py` (`PRAZO_EMPRESTIMO_DIAS`) e pode ser ajustado por empréstimo no admin (campo *Devolver até*).

## Contrato com o ESP32
O navegador do balcão assina o tópico MQTT por WebSocket (`mqtt.js`). Configure em `sge/settings.py`:
```python
MQTT_BROKER_WS_URL = "wss://broker.hivemq.com:8884/mqtt"   # broker público de TESTE
MQTT_TOPIC = "sge/biblioteca/ceti/leitura"                  # troque por um tópico só seu
```
O ESP32 deve **publicar o UID em hexadecimal minúsculo** nesse tópico, sem `retain`. Aceitos:
`5687ebc2`, `Tag: 5687ebc2`, `56:87:eb:c2` ou JSON `{"tag":"5687ebc2"}`.
Monte o UID percorrendo `uid.size` (4 bytes na Mifare 1K, 7 na NTAG).

> Broker público é visível a qualquer pessoa. Em uso real na escola, use um broker próprio com usuário/senha e TLS.

## Cadastro de livros
Admin › Livros: nome, autor, categoria e capa. O **Idtag** (UID da etiqueta colada no livro) pode ficar
em branco e ser preenchido quando as etiquetas chegarem; sem ele o livro só entra no balcão pela lista.

## Antes de colocar em produção
- Troque `SECRET_KEY`, ponha `DEBUG = False` e preencha `ALLOWED_HOSTS`.
- SQLite e uploads em disco não funcionam na Vercel (sistema de arquivos efêmero): use Postgres e armazenamento externo para as capas.
- O campo `idtag` do usuário continua existindo, mas o fluxo atual não o usa.

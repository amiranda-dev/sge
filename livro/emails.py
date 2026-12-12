"""E-mails do sistema. Uma falha de envio nunca deve impedir o cadastro ou o empréstimo."""
import logging
import threading
from contextlib import contextmanager

from django.conf import settings
from django.core.mail import get_connection, send_mail
from django.db import connections
from django.utils import timezone
from django.utils.formats import date_format

log = logging.getLogger(__name__)

_local = threading.local()  # conexão SMTP reaproveitada dentro de conexao_unica() (uma por thread)


@contextmanager
def conexao_unica():
    """Usa um só login no Gmail para vários e-mails (o login leva de 2 a 4 s).
    Usado pelo comando enviar_lembretes, que pode mandar vários e-mails de uma vez."""
    con = get_connection()
    try:
        con.open()
    except Exception:  # sem conexão: cada envio tenta sozinho e registra a falha
        log.exception("Não foi possível abrir a conexão de e-mail.")
        yield
        return
    _local.conexao = con
    try:
        yield
    finally:
        _local.conexao = None
        try:
            con.close()
        except Exception:
            pass


def _data(dt):
    return date_format(timezone.localtime(dt), "d/m/Y")


def _enviar(assunto, corpo, usuario):
    if not usuario.email:
        return False
    rodape = (f"\n\nAcesse o sistema da biblioteca: {settings.SITE_URL}/"
              f"\n\n--\n{settings.NOME_BIBLIOTECA}\nEsta é uma mensagem automática.")
    try:
        send_mail(f"[{settings.NOME_BIBLIOTECA}] {assunto}", corpo + rodape, None, [usuario.email],
                  connection=getattr(_local, "conexao", None))
        return True
    except Exception:  # SMTP fora do ar, senha errada, etc.
        log.exception("Falha ao enviar e-mail para %s", usuario.email)
        return False


def agendar(funcao, *args):
    """Envia o e-mail SEM fazer a tela esperar (o login no Gmail leva de 2 a 4 s).

    Com EMAIL_EM_SEGUNDO_PLANO ligado, o e-mail sai numa thread separada logo depois da resposta,
    e devolve True (uma falha fica registrada no log). Desligado (testes), envia na hora e devolve
    o resultado real. O comando enviar_lembretes NÃO usa isto: ele precisa saber se o envio deu certo."""
    if not getattr(settings, "EMAIL_EM_SEGUNDO_PLANO", False):
        return funcao(*args)

    def tarefa():
        try:
            funcao(*args)
        finally:
            connections.close_all()  # a thread pode ter aberto conexão com o banco

    threading.Thread(target=tarefa, name="envio-email").start()
    return True


def enviar_boas_vindas(usuario):
    return _enviar(
        "Cadastro realizado",
        f"Olá, {usuario.nome}!\n\nSeu cadastro no sistema da biblioteca foi realizado com sucesso. "
        "Agora você pode consultar o acervo, escolher um livro e levá-lo ao bibliotecário para o empréstimo.",
        usuario,
    )


def enviar_conta_criada(usuario):
    """Conta criada pelo bibliotecário. A senha NÃO vai no e-mail: o bibliotecário informa pessoalmente."""
    return _enviar(
        "Sua conta foi criada",
        f"Olá, {usuario.nome}!\n\nO bibliotecário criou sua conta no site da biblioteca.\n\n"
        f"Para entrar, use o e-mail {usuario.email} e a senha que o bibliotecário informou a você.\n"
        "Depois de entrar, troque a senha em Menu → Alterar senha.\n\n"
        "No site você consulta o acervo, acompanha seus empréstimos e renova os livros.",
        usuario,
    )


def enviar_senha_alterada(usuario, pelo_bibliotecario=False):
    """Aviso de segurança: a senha da conta mudou. A senha nova NUNCA vai no e-mail."""
    agora = timezone.localtime()
    quando = f"em {date_format(agora, 'd/m/Y')} às {date_format(agora, 'H:i')}"
    if pelo_bibliotecario:
        inicio = (f"O bibliotecário definiu uma nova senha para a sua conta no site da biblioteca {quando}.\n\n"
                  "Se você pediu essa troca, use a senha que o bibliotecário informou e depois troque-a "
                  "por uma senha só sua em Menu → Alterar senha.")
        se_nao = "Se você NÃO pediu essa troca"
    else:
        inicio = (f"A senha da sua conta no site da biblioteca foi alterada {quando}.\n\n"
                  "Se foi você, está tudo certo e não precisa fazer nada.")
        se_nao = "Se NÃO foi você"
    return _enviar(
        "Sua senha foi alterada",
        f"Olá, {usuario.nome}!\n\n{inicio}\n\n"
        f"{se_nao}, procure o bibliotecário na biblioteca da escola o quanto antes. "
        "Ele pode definir uma nova senha e proteger a sua conta.",
        usuario,
    )


def enviar_emprestimo(emp):
    return _enviar(
        "Empréstimo registrado",
        f"Olá, {emp.usuario.nome}!\n\nFoi registrado o empréstimo do livro “{emp.livro.nome}” "
        f"em {_data(emp.data_emprestimo)}.\n\nData de devolução: {_data(emp.data_prevista)}.\n\n"
        "Leve o livro ao bibliotecário até essa data." + _renovar_txt(emp),
        emp.usuario,
    )


def _renovar_txt(emp):
    if not emp.renovacoes_restantes:
        return "\n\nVocê já usou todas as renovações deste empréstimo."
    restam = f"restam {emp.renovacoes_restantes} renovação(ões)"
    if emp.motivo_nao_renova() is None:
        return (f"\n\nSe precisar de mais tempo, você pode renovar pelo site em “Meus empréstimos” ({restam}).")
    libera = emp.renovacao_liberada_em
    return (f"\n\nSe precisar de mais tempo, a renovação pelo site (“Meus empréstimos”) fica liberada "
            f"a partir de {libera:%d/%m} ({restam}).")


def enviar_lembrete(emp, hoje=False):
    quando = "termina HOJE" if hoje else "termina amanhã"
    return _enviar(
        "Lembrete: devolução hoje" if hoje else "Lembrete: devolução amanhã",
        f"Olá, {emp.usuario.nome}!\n\nO prazo para devolver o livro “{emp.livro.nome}” "
        f"{quando}, {_data(emp.data_prevista)}. Leve-o ao bibliotecário até o fim do dia." + _renovar_txt(emp),
        emp.usuario,
    )


def enviar_renovacao(emp):
    return _enviar(
        "Empréstimo renovado",
        f"Olá, {emp.usuario.nome}!\n\nO empréstimo do livro “{emp.livro.nome}” foi renovado "
        f"({emp.renovacoes} de {emp.MAX_RENOVACOES}).\n\nNovo prazo de devolução: {_data(emp.data_prevista)}."
        + _renovar_txt(emp),
        emp.usuario,
    )


def enviar_devolucao(emp):
    """Confirma ao aluno que o bibliotecário recebeu o livro."""
    quando = timezone.localtime(emp.data_devolucao)
    atraso = 0
    if emp.data_prevista:
        atraso = (quando.date() - timezone.localtime(emp.data_prevista).date()).days
    situacao = (f"Devolvido com {atraso} dia{'s' if atraso > 1 else ''} de atraso. "
                "Nas próximas vezes, lembre-se de que é possível renovar pelo site na véspera do prazo."
                if atraso > 0 else "Devolvido no prazo, obrigado!")
    return _enviar(
        "Devolução registrada",
        f"Olá, {emp.usuario.nome}!\n\nRecebemos o livro “{emp.livro.nome}” em "
        f"{date_format(quando, 'd/m/Y')} às {quando:%H:%M}.\n\n{situacao}\n\n"
        "Que tal avaliar o livro? Entre no site, em “Meus empréstimos” → Avaliação.",
        emp.usuario,
    )


def enviar_atraso(emp):
    return _enviar(
        "Devolução em atraso",
        f"Olá, {emp.usuario.nome}!\n\nO livro “{emp.livro.nome}” deveria ter sido devolvido em "
        f"{_data(emp.data_prevista)}. Por favor, devolva-o ao bibliotecário o quanto antes.",
        emp.usuario,
    )

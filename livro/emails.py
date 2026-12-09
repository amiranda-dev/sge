"""E-mails do sistema. Uma falha de envio nunca deve impedir o cadastro ou o empréstimo."""
import logging

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone
from django.utils.formats import date_format

log = logging.getLogger(__name__)


def _data(dt):
    return date_format(timezone.localtime(dt), "d/m/Y")


def _enviar(assunto, corpo, usuario):
    if not usuario.email:
        return False
    rodape = f"\n\n--\n{settings.NOME_BIBLIOTECA}\nEsta é uma mensagem automática."
    try:
        send_mail(f"[{settings.NOME_BIBLIOTECA}] {assunto}", corpo + rodape, None, [usuario.email])
        return True
    except Exception:  # SMTP fora do ar, senha errada, etc.
        log.exception("Falha ao enviar e-mail para %s", usuario.email)
        return False


def enviar_boas_vindas(usuario):
    return _enviar(
        "Cadastro realizado",
        f"Olá, {usuario.nome}!\n\nSeu cadastro no sistema da biblioteca foi realizado com sucesso. "
        "Agora você pode consultar o acervo, escolher um livro e levá-lo ao bibliotecário para o empréstimo.",
        usuario,
    )


def enviar_emprestimo(emp):
    return _enviar(
        "Empréstimo registrado",
        f"Olá, {emp.usuario.nome}!\n\nFoi registrado o empréstimo do livro “{emp.livro.nome}” "
        f"em {_data(emp.data_emprestimo)}.\n\nData de devolução: {_data(emp.data_prevista)}.\n\n"
        "Leve o livro ao bibliotecário até essa data.",
        emp.usuario,
    )


def _renovar_txt(emp):
    if emp.renovacoes_restantes:
        return (f"\n\nSe precisar de mais tempo, você pode renovar pelo site em “Meus empréstimos” "
                f"(restam {emp.renovacoes_restantes} renovação(ões)).")
    return "\n\nVocê já usou todas as renovações deste empréstimo."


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


def enviar_atraso(emp):
    return _enviar(
        "Devolução em atraso",
        f"Olá, {emp.usuario.nome}!\n\nO livro “{emp.livro.nome}” deveria ter sido devolvido em "
        f"{_data(emp.data_prevista)}. Por favor, devolva-o ao bibliotecário o quanto antes.",
        emp.usuario,
    )

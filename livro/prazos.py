"""Cálculo do prazo de devolução em DIAS ÚTEIS.

Regra: prazo = data de hoje + PRAZO_EMPRESTIMO_DIAS (7). Se cair em sábado, domingo ou feriado,
passa para o próximo dia útil. O aluno pode devolver até o FIM desse dia (23:59:59).
"""
from datetime import date, datetime, time, timedelta

from django.conf import settings
from django.utils import timezone

# Feriados nacionais de data fixa (dia, mês).
FERIADOS_FIXOS = {
    (1, 1),    # Confraternização Universal
    (21, 4),   # Tiradentes
    (1, 5),    # Dia do Trabalho
    (7, 9),    # Independência
    (12, 10),  # Nossa Senhora Aparecida
    (2, 11),   # Finados
    (15, 11),  # Proclamação da República
    (20, 11),  # Dia Nacional de Zumbi e da Consciência Negra
    (25, 12),  # Natal
}


def pascoa(ano):
    """Domingo de Páscoa (algoritmo de Meeus/Jones/Butcher)."""
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes = (h + l - 7 * m + 114) // 31
    dia = ((h + l - 7 * m + 114) % 31) + 1
    return date(ano, mes, dia)


def e_feriado(dia):
    if (dia.day, dia.month) in FERIADOS_FIXOS:
        return True
    if dia == pascoa(dia.year) - timedelta(days=2):  # Sexta-feira Santa
        return True
    # Feriados estaduais/municipais e recessos da escola, configuráveis no settings.py.
    extras = getattr(settings, "FERIADOS_EXTRAS", [])
    return dia.strftime("%d/%m") in extras or dia.strftime("%d/%m/%Y") in extras


def e_dia_util(dia):
    return dia.weekday() < 5 and not e_feriado(dia)  # 0=segunda ... 4=sexta


def proximo_dia_util(dia):
    while not e_dia_util(dia):
        dia += timedelta(days=1)
    return dia


def fim_do_dia(dia):
    """23:59:59 do dia, no fuso da escola."""
    return timezone.make_aware(datetime.combine(dia, time(23, 59, 59)))


def calcular_prazo(inicio=None):
    """Prazo de devolução contando a partir de `inicio` (data/hora; padrão: agora)."""
    inicio = inicio or timezone.now()
    dia = timezone.localtime(inicio).date() + timedelta(days=settings.PRAZO_EMPRESTIMO_DIAS)
    return fim_do_dia(proximo_dia_util(dia))

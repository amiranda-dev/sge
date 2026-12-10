"""Limite de tentativas de login (proteção contra força bruta).

Depois de LOGIN_MAX_TENTATIVAS senhas erradas para o mesmo e-mail, esse e-mail fica
bloqueado por LOGIN_BLOQUEIO_MINUTOS, mesmo que a próxima senha esteja certa.
Vale para o login do site e para o /admin/.

O contador fica na tabela de sessões do Django, que já existe no banco: não precisa de
tabela nova nem de migração, e funciona igual no SQLite (local) e no Neon (Vercel).
A chave da linha é derivada do e-mail com a SECRET_KEY, então ninguém de fora consegue
adivinhá-la nem usá-la como cookie de sessão.
"""
import hashlib
import hmac
import json
import math
from datetime import timedelta

from django.conf import settings
from django.contrib.sessions.models import Session
from django.db import transaction
from django.utils import timezone


def _chave(email):
    normal = (email or "").strip().lower()
    assinatura = hmac.new(settings.SECRET_KEY.encode(), normal.encode(), hashlib.sha256).hexdigest()
    return "lim" + assinatura[:37]  # a coluna session_key aceita até 40 caracteres


def _tentativas(linha):
    try:
        return int(json.loads(linha.session_data).get("n", 0))
    except (ValueError, TypeError, AttributeError):
        return 0


def minutos_bloqueado(email):
    """Quantos minutos faltam para liberar este e-mail (0 = liberado)."""
    if not email:
        return 0
    agora = timezone.now()
    linha = Session.objects.filter(session_key=_chave(email), expire_date__gt=agora).first()
    if not linha or _tentativas(linha) < settings.LOGIN_MAX_TENTATIVAS:
        return 0
    return max(1, math.ceil((linha.expire_date - agora).total_seconds() / 60))


def registrar_falha(email):
    """Conta uma senha errada. Durante o bloqueio, não prolonga o prazo."""
    if not email:
        return
    chave, agora = _chave(email), timezone.now()
    with transaction.atomic():
        linha = Session.objects.select_for_update().filter(session_key=chave).first()
        n = _tentativas(linha) if linha and linha.expire_date > agora else 0
        if n >= settings.LOGIN_MAX_TENTATIVAS:
            return
        Session.objects.update_or_create(session_key=chave, defaults={
            "session_data": json.dumps({"n": n + 1}),
            "expire_date": agora + timedelta(minutes=settings.LOGIN_BLOQUEIO_MINUTOS),
        })


def limpar(email):
    """Zera a contagem (login certo ou senha nova definida pelo bibliotecário)."""
    if email:
        Session.objects.filter(session_key=_chave(email)).delete()

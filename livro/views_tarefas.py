"""Tarefas automáticas chamadas pela Vercel (Vercel Cron), no lugar do lembretes.bat.

A Vercel chama GET /tarefas/lembretes/ uma vez por dia (ver vercel.json) enviando o cabeçalho
"Authorization: Bearer <CRON_SECRET>". Sem a senha certa, ninguém consegue disparar os e-mails.
"""
import hmac
import io

from django.conf import settings
from django.core.management import call_command
from django.http import JsonResponse
from django.views.decorators.http import require_GET


@require_GET
def lembretes(request):
    segredo = settings.CRON_SECRET
    enviado = request.headers.get("Authorization", "")
    if not segredo or not hmac.compare_digest(enviado.encode(), f"Bearer {segredo}".encode()):
        return JsonResponse({"ok": False, "erro": "Não autorizado."}, status=401)
    saida = io.StringIO()
    call_command("enviar_lembretes", stdout=saida)
    return JsonResponse({"ok": True, "resultado": saida.getvalue().strip()})

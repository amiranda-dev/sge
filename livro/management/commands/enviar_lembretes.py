from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from livro import emails
from livro.models import Emprestimo


class Command(BaseCommand):
    help = (
        "Envia por e-mail o lembrete de devolução (na véspera do prazo e no próprio dia) "
        "e o aviso de atraso. Cada aviso é enviado uma única vez por prazo "
        "(ao renovar, os lembretes valem de novo para o novo prazo). Rode uma vez por dia."
    )

    def handle(self, *args, **opts):
        hoje = timezone.localdate()
        abertos = Emprestimo.objects.filter(data_devolucao__isnull=True).select_related("livro", "usuario")
        with emails.conexao_unica():
            lembretes, atrasos = self._enviar(abertos, hoje)
        self.stdout.write(self.style.SUCCESS(f"Lembretes enviados: {lembretes} | Avisos de atraso: {atrasos}"))

    def _enviar(self, abertos, hoje):
        lembretes = atrasos = 0
        for emp in abertos:
            if emp.data_prevista is None:  # empréstimo anterior à criação do prazo
                continue
            prazo = timezone.localtime(emp.data_prevista).date()
            if hoje > prazo:
                if not emp.atraso_enviado and emails.enviar_atraso(emp):
                    emp.atraso_enviado = True
                    emp.save(update_fields=["atraso_enviado"])
                    atrasos += 1
            elif hoje == prazo:
                if not emp.lembrete_dia_enviado and emails.enviar_lembrete(emp, hoje=True):
                    emp.lembrete_dia_enviado = True
                    emp.save(update_fields=["lembrete_dia_enviado"])
                    lembretes += 1
            elif hoje == prazo - timedelta(days=1):
                if not emp.lembrete_enviado and emails.enviar_lembrete(emp, hoje=False):
                    emp.lembrete_enviado = True
                    emp.save(update_fields=["lembrete_enviado"])
                    lembretes += 1
        return lembretes, atrasos

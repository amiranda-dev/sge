from django.conf import settings

from .models import Livro


def mqtt(request):
    ctx = {
        "MQTT_BROKER_WS_URL": settings.MQTT_BROKER_WS_URL,
        "MQTT_TOPIC": settings.MQTT_TOPIC,
        "PRAZO_EMPRESTIMO_DIAS": settings.PRAZO_EMPRESTIMO_DIAS,
    }
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        ctx["total_livros"] = Livro.objects.count()
        ctx["e_bibliotecario"] = user.has_perm("livro.add_emprestimo")
    return ctx

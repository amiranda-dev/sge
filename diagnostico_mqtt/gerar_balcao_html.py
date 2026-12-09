"""Gera diagnostico_mqtt/balcao.html (a página real do Balcão) para os testes no navegador simulado.
Só LÊ o banco: não faz login nem grava nada. O arquivo gerado tem nomes e e-mails de alunos:
não publique (já está no .gitignore).

Uso (na pasta do projeto):  python manage.py shell < diagnostico_mqtt/gerar_balcao_html.py
"""
from pathlib import Path

from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import RequestFactory

from livro import views
from usuarios.models import Usuario

u = Usuario.objects.filter(is_superuser=True).first() or Usuario.objects.filter(is_staff=True).first()
r = RequestFactory().get("/balcao/")
r.user, r.session = u, {}
r._messages = FallbackStorage(r)
destino = Path("diagnostico_mqtt") / "balcao.html"
destino.write_bytes(views.balcao(r).content)
print("Gerado:", destino.resolve())

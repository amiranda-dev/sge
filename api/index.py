"""Ponto de entrada do site na Vercel.

A Vercel liga esta função a cada visita e repassa o pedido ao Django (a mesma aplicação do
sge/wsgi.py). O vercel.json manda todos os endereços do site para cá.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "sge.settings")

from django.core.wsgi import get_wsgi_application  # noqa: E402

app = get_wsgi_application()

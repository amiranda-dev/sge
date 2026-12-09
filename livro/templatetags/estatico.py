"""{% static_v 'arquivo.js' %}: igual ao {% static %}, mas acrescenta ?v=<data de modificação>.
Quando o arquivo muda, o endereço muda e o navegador baixa a versão nova (não usa o cache antigo)."""
from pathlib import Path

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static

register = template.Library()


@register.simple_tag
def static_v(caminho):
    url = static(caminho)
    arquivo = finders.find(caminho)
    if arquivo:
        url += f"?v={int(Path(arquivo).stat().st_mtime)}"
    return url

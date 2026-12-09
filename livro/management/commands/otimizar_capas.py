"""Reduz as capas que já estão cadastradas (as novas já são reduzidas ao salvar).

Uso:
  python manage.py otimizar_capas            -> só mostra o que faria (não muda nada)
  python manage.py otimizar_capas --aplicar  -> reduz de verdade

ATENÇÃO: com --aplicar, a foto original é substituída pela versão reduzida.
Faça uma cópia da pasta media/ antes, se quiser guardar os originais.
"""
from django.core.management.base import BaseCommand

from livro.imagens import reduzir_capa
from livro.models import Livro


class Command(BaseCommand):
    help = "Reduz as capas já cadastradas para no máximo 600×900 em JPEG (use --aplicar para gravar)."

    def add_arguments(self, parser):
        parser.add_argument("--aplicar", action="store_true", help="Grava as capas reduzidas (sem isso, só simula).")

    def handle(self, *args, aplicar=False, **opts):
        antes_total = depois_total = 0
        for livro in Livro.objects.exclude(img="").exclude(img__isnull=True):
            try:
                with livro.img.open("rb") as f:
                    dados = f.read()
            except OSError:
                self.stdout.write(self.style.WARNING(f"Arquivo não encontrado: {livro.img.name} ({livro.nome})"))
                continue
            menor = reduzir_capa(dados, livro.img.name.rsplit("/", 1)[-1])
            if menor is None or menor.size >= len(dados):
                self.stdout.write(f"Já está bom: {livro.nome} ({len(dados) // 1024} KB)")
                continue
            antes_total += len(dados)
            depois_total += menor.size
            self.stdout.write(f"{livro.nome}: {len(dados) // 1024} KB -> {menor.size // 1024} KB")
            if aplicar:
                antigo = livro.img.name
                livro.img.save(menor.name, menor, save=True)
                if antigo != livro.img.name:
                    livro.img.storage.delete(antigo)
        acao = "Reduzidas" if aplicar else "Seriam reduzidas (simulação; use --aplicar)"
        self.stdout.write(self.style.SUCCESS(
            f"{acao}: {antes_total // 1024} KB -> {depois_total // 1024} KB no total."))

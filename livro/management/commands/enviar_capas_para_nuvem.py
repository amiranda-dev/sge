"""Envia as capas da pasta media/ (do computador) para o Cloudinary e atualiza os livros no banco.

Usado uma vez, ao levar o sistema para a Vercel, DEPOIS de copiar os dados para o Neon.
Rode no computador com as variáveis DATABASE_URL (Neon) e CLOUDINARY_URL definidas:

  python manage.py enviar_capas_para_nuvem            -> só mostra o que faria
  python manage.py enviar_capas_para_nuvem --aplicar  -> envia de verdade

A pasta media/ do computador NÃO é alterada.
"""
import os
import posixpath

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.core.management.base import BaseCommand, CommandError

from livro.armazenamento import CloudinaryStorage
from livro.imagens import reduzir_capa
from livro.models import Livro


class Command(BaseCommand):
    help = "Envia as capas da pasta media/ para o Cloudinary (use --aplicar para enviar de verdade)."

    def add_arguments(self, parser):
        parser.add_argument("--aplicar", action="store_true", help="Envia de verdade (sem isso, só simula).")

    def handle(self, *args, aplicar=False, **opts):
        if not os.environ.get("CLOUDINARY_URL"):
            raise CommandError("Defina a variável CLOUDINARY_URL antes (está no painel do Cloudinary).")
        local = FileSystemStorage(location=settings.MEDIA_ROOT)
        nuvem = CloudinaryStorage()
        enviadas = puladas = 0
        for livro in Livro.objects.exclude(img="").exclude(img__isnull=True).order_by("pk"):
            nome = livro.img.name
            if not local.exists(nome):
                self.stdout.write(f"Pulado (arquivo não está na pasta media/ ou já está na nuvem): {livro.nome}")
                puladas += 1
                continue
            with local.open(nome, "rb") as f:
                dados = f.read()
            arquivo = posixpath.basename(nome)
            capa = reduzir_capa(dados, arquivo) or ContentFile(dados, name=arquivo)
            if aplicar:
                novo_nome = nuvem.save(f"capa_livro/{capa.name}", capa)
                Livro.objects.filter(pk=livro.pk).update(img=novo_nome)
                self.stdout.write(f"Enviada: {livro.nome} -> {novo_nome}")
            else:
                self.stdout.write(f"Seria enviada: {livro.nome} ({len(dados) // 1024} KB)")
            enviadas += 1
        acao = "Enviadas" if aplicar else "Seriam enviadas (simulação; use --aplicar)"
        self.stdout.write(self.style.SUCCESS(f"{acao}: {enviadas} | Puladas: {puladas}"))

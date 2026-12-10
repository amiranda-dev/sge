"""Testes das partes usadas na publicação na Vercel (nada aqui acessa a internet)."""
import os
import tempfile
from io import StringIO
from unittest import mock

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Emprestimo, Livro
from .prazos import fim_do_dia
from .tests import BaseTestCase


class TarefaLembretesTests(BaseTestCase):
    """GET /tarefas/lembretes/ substitui o lembretes.bat na Vercel (Vercel Cron)."""

    def chamar(self, auth=None):
        extra = {"HTTP_AUTHORIZATION": auth} if auth else {}
        return self.client.get(reverse("tarefa_lembretes"), **extra)

    @override_settings(CRON_SECRET="segredo-do-cron")
    def test_sem_senha_ou_senha_errada_nao_envia(self):
        self.assertEqual(self.chamar().status_code, 401)
        self.assertEqual(self.chamar("Bearer errado").status_code, 401)
        self.assertEqual(self.chamar("segredo-do-cron").status_code, 401)  # falta o "Bearer "

    @override_settings(CRON_SECRET="")
    def test_sem_cron_secret_configurado_fica_fechado(self):
        self.assertEqual(self.chamar("Bearer ").status_code, 401)

    @override_settings(CRON_SECRET="segredo-do-cron")
    def test_com_senha_certa_envia_os_lembretes(self):
        Emprestimo.objects.create(livro=self.livro, usuario=self.aluno,
                                  data_prevista=fim_do_dia(timezone.localdate()))
        mail.outbox.clear()
        r = self.chamar("Bearer segredo-do-cron")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Lembretes enviados: 1", r.json()["resultado"])
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(self.client.post(reverse("tarefa_lembretes")).status_code, 405)

    def test_varios_lembretes_usam_uma_so_conexao(self):
        outro = Livro.objects.create(nome="Outro", autor="A", categoria=self.cat)
        for livro in (self.livro, outro):
            Emprestimo.objects.create(livro=livro, usuario=self.aluno, data_prevista=fim_do_dia(timezone.localdate()))
        aberturas = []
        from django.core.mail.backends.locmem import EmailBackend
        original = EmailBackend.open
        with mock.patch.object(EmailBackend, "open", autospec=True,
                               side_effect=lambda s: aberturas.append(1) or original(s)):
            call_command("enviar_lembretes", stdout=StringIO())
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(len(aberturas), 1)


class CloudinaryStorageTests(BaseTestCase):
    """O Cloudinary é simulado: nenhum arquivo sai do computador nos testes."""

    def storage(self):
        from .armazenamento import CloudinaryStorage
        return CloudinaryStorage()

    def test_salvar_devolve_o_nome_no_cloudinary(self):
        resposta = {"public_id": "capa_livro/isbn_123_ab12", "format": "jpg"}
        with mock.patch("cloudinary.uploader.upload", return_value=resposta) as enviar:
            nome = self.storage().save("capa_livro/isbn_123.jpg", SimpleUploadedFile("isbn_123.jpg", b"x"))
        self.assertEqual(nome, "capa_livro/isbn_123_ab12.jpg")
        _, kwargs = enviar.call_args
        self.assertEqual((kwargs["folder"], kwargs["public_id"]), ("capa_livro", "isbn_123"))
        self.assertFalse(kwargs["overwrite"])

    def test_endereco_e_https_e_apagar(self):
        import cloudinary
        cloudinary.config(cloud_name="demo")
        url = self.storage().url("capa_livro/isbn_123_ab12.jpg")
        self.assertTrue(url.startswith("https://"))
        self.assertIn("capa_livro/isbn_123_ab12.jpg", url)
        with mock.patch("cloudinary.uploader.destroy") as apagar:
            self.storage().delete("capa_livro/isbn_123_ab12.jpg")
        apagar.assert_called_once_with("capa_livro/isbn_123_ab12", resource_type="image")


class EnviarCapasParaNuvemTests(BaseTestCase):
    def foto(self):
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (1200, 1800), "red").save(buf, "JPEG")
        return buf.getvalue()

    def test_sem_cloudinary_url_avisa(self):
        with mock.patch.dict(os.environ, {"CLOUDINARY_URL": ""}):
            with self.assertRaises(CommandError):
                call_command("enviar_capas_para_nuvem", stdout=StringIO())

    def test_simula_e_depois_envia(self):
        with tempfile.TemporaryDirectory() as pasta, self.settings(MEDIA_ROOT=pasta):
            self.livro.img.save("capa.jpg", SimpleUploadedFile("capa.jpg", self.foto()), save=True)
            nome_local = self.livro.img.name
            resposta = {"public_id": "capa_livro/capa_xy", "format": "jpg"}
            with mock.patch.dict(os.environ, {"CLOUDINARY_URL": "cloudinary://a:b@demo"}), \
                    mock.patch("cloudinary.uploader.upload", return_value=resposta) as enviar:
                saida = StringIO()
                call_command("enviar_capas_para_nuvem", stdout=saida)
                self.assertIn("Seriam enviadas", saida.getvalue())
                enviar.assert_not_called()
                self.livro.refresh_from_db()
                self.assertEqual(self.livro.img.name, nome_local)

                call_command("enviar_capas_para_nuvem", "--aplicar", stdout=StringIO())
                enviar.assert_called_once()
            self.livro.refresh_from_db()
            self.assertEqual(self.livro.img.name, "capa_livro/capa_xy.jpg")


class ArquivosEstaticosTests(BaseTestCase):
    def test_whitenoise_serve_o_css_sem_runserver(self):
        r = self.client.get("/static/livro/tema.css")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/css", r["Content-Type"])

    def test_ponto_de_entrada_da_vercel(self):
        from api.index import app
        self.assertTrue(callable(app))

    def test_formulario_de_livro_reduz_foto_no_navegador(self):
        self.entrar("bib@ceti.br")
        r = self.client.get(reverse("painel_livro_novo"))
        self.assertContains(r, "data-reduzir-foto")
        self.assertContains(r, 'accept="image/*"')
        self.assertContains(r, "livro/reduzir_foto.js")

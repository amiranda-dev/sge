"""Testes de desempenho: o número de consultas ao banco de cada tela NÃO pode crescer
com o tamanho do acervo (evita o problema "N+1": uma consulta extra para cada livro da lista)."""
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from usuarios.models import Usuario

from .models import Categoria, Emprestimo, Livro
from .tests import BaseTestCase


class ConsultasPorTelaTests(BaseTestCase):
    def popular(self, n):
        """Cria n livros, n alunos e n empréstimos (metade devolvidos)."""
        cats = [Categoria.objects.get_or_create(nome=f"Cat {i}")[0] for i in range(3)]
        for i in range(n):
            livro = Livro.objects.create(nome=f"Livro {n}-{i}", autor="Autor", categoria=cats[i % 3])
            aluno = Usuario.objects.create_user(f"a{n}-{i}@ceti.br", None, nome=f"Aluno {i}",
                                                matricula=f"{n}{i:04d}", serie="1", turma="A")
            emp = Emprestimo.objects.create(livro=livro, usuario=aluno if i % 2 else self.aluno)
            if i % 2:
                livro.emprestado, livro.usuario = True, aluno
                livro.save()
            else:
                emp.data_devolucao = emp.data_emprestimo
                emp.save()

    def contar(self, url):
        with CaptureQueriesContext(connection) as c:
            r = self.client.get(url)
        self.assertEqual(r.status_code, 200, url)
        return len(c.captured_queries)

    def medir_telas(self):
        telas = {
            "acervo": reverse("home"),
            "detalhe": reverse("detalhe", args=[self.livro.pk]),
            "meus_emprestimos": reverse("emprestimos"),
        }
        self.entrar("aluno@ceti.br")
        r = {nome: self.contar(url) for nome, url in telas.items()}
        self.client.logout()
        self.entrar("bib@ceti.br")
        for nome in ["balcao", "painel", "painel_livros", "painel_emprestimos", "painel_alunos",
                     "painel_categorias"]:
            r[nome] = self.contar(reverse(nome))
        self.client.logout()
        return r

    def test_consultas_nao_crescem_com_o_acervo(self):
        self.popular(5)
        pequeno = self.medir_telas()
        self.popular(40)
        grande = self.medir_telas()
        for tela in pequeno:
            self.assertEqual(grande[tela], pequeno[tela],
                             f"{tela}: {pequeno[tela]} consultas com 5 livros, {grande[tela]} com 45")


class CapaReduzidaTests(BaseTestCase):
    def foto(self, largura, altura, formato="JPEG", modo="RGB", exif_rotacao=None):
        import io
        from PIL import Image
        img = Image.new(modo, (largura, altura), "red" if modo == "RGB" else (255, 0, 0, 128))
        buf = io.BytesIO()
        extra = {}
        if exif_rotacao:
            exif = Image.Exif()
            exif[0x0112] = exif_rotacao  # 6 = foto tirada com o celular "deitado"
            extra["exif"] = exif
        img.save(buf, formato, **extra)
        return buf.getvalue()

    def test_foto_grande_vira_jpeg_pequeno(self):
        import io
        from PIL import Image
        from .imagens import reduzir_capa
        grande = self.foto(3000, 4000)
        menor = reduzir_capa(grande, "IMG_2024.png")
        img = Image.open(io.BytesIO(menor.read()))
        self.assertEqual(img.format, "JPEG")
        self.assertLessEqual(img.size[0], 600)
        self.assertLessEqual(img.size[1], 900)
        self.assertEqual(menor.name, "IMG_2024.jpg")

    def test_rotacao_do_celular_e_transparencia(self):
        import io
        from PIL import Image
        from .imagens import reduzir_capa
        deitada = reduzir_capa(self.foto(800, 400, exif_rotacao=6))    # 800x400 + "girar 90°"
        self.assertGreater(Image.open(io.BytesIO(deitada.read())).size[1], 400)  # ficou em pé
        png = reduzir_capa(self.foto(300, 450, "PNG", "RGBA"))
        self.assertEqual(Image.open(io.BytesIO(png.read())).mode, "RGB")
        self.assertIsNone(reduzir_capa(b"isto nao e uma imagem"))

    def test_upload_no_painel_grava_a_capa_reduzida(self):
        import tempfile
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        with tempfile.TemporaryDirectory() as pasta, self.settings(MEDIA_ROOT=pasta):
            self.entrar("bib@ceti.br")
            foto = SimpleUploadedFile("celular.jpg", self.foto(2400, 3200), content_type="image/jpeg")
            r = self.client.post(reverse("painel_livro_novo"), {
                "nome": "Livro com foto", "autor": "A", "categoria": self.cat.pk, "data_publicacao": "2020-01-01",
                "edicao": "1", "idioma": "PT-BR", "idtag": "", "img": foto})
            self.assertRedirects(r, reverse("painel_livros"))
            livro = Livro.objects.get(nome="Livro com foto")
            with Image.open(livro.img.path) as img:
                self.assertLessEqual(img.size, (600, 900))

    def test_arquivo_que_nao_e_imagem_e_recusado(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.entrar("bib@ceti.br")
        r = self.client.post(reverse("painel_livro_novo"), {
            "nome": "X", "autor": "A", "categoria": self.cat.pk, "data_publicacao": "2020-01-01",
            "edicao": "1", "idioma": "PT-BR", "idtag": "",
            "img": SimpleUploadedFile("virus.jpg", b"nao sou imagem", content_type="image/jpeg")})
        self.assertFalse(Livro.objects.filter(nome="X").exists())
        self.assertEqual(r.status_code, 200)


class EmailEmSegundoPlanoTests(BaseTestCase):
    def test_balcao_responde_sem_esperar_o_email(self):
        import threading
        import time
        from unittest import mock
        from django.core import mail
        from . import emails
        mail.outbox.clear()
        envio_lento = lambda *a, **k: time.sleep(1.5) or 1  # simula o Gmail demorando
        self.entrar("bib@ceti.br")
        with self.settings(EMAIL_EM_SEGUNDO_PLANO=True), mock.patch.object(emails, "send_mail", side_effect=envio_lento) as enviar:
            inicio = time.perf_counter()
            r = self.client.post(reverse("api_balcao"), {"acao": "emprestimo", "usuario_id": self.aluno.pk,
                                                         "livro_id": self.livro.pk}, content_type="application/json")
            tempo = time.perf_counter() - inicio
            self.assertEqual(r.status_code, 200)
            self.assertLess(tempo, 1.0)                     # não esperou os 1,5 s do e-mail
            for t in threading.enumerate():                 # espera a thread terminar
                if t.name == "envio-email":
                    t.join(5)
            self.assertEqual(enviar.call_count, 1)          # e o e-mail saiu mesmo assim

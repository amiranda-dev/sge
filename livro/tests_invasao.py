"""Teste de invasão: cada teste é um ataque. Se o teste passa, o ataque FALHOU.
Roda no banco de TESTE (descartável), nunca no db.sqlite3 nem no Neon."""
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, override_settings
from django.urls import reverse

from usuarios.models import Usuario

from .models import Emprestimo
from .tests import BaseTestCase, operar


class RedirecionamentoAbertoTests(BaseTestCase):
    """Ataque: link de login que, depois de entrar, leva a um site falso."""

    def test_next_para_site_externo_e_ignorado(self):
        for destino in ("https://site-falso.com/", "//site-falso.com/", "/\\site-falso.com",
                        "\\\\site-falso.com", "https:site-falso.com", " //site-falso.com"):
            c = Client()
            r = c.post(f"{reverse('login')}?next={destino}", {"email": "aluno@ceti.br", "senha": "Senha#12345"})
            self.assertEqual(r.status_code, 302, destino)
            self.assertNotIn("site-falso", r["Location"], destino)


class ForcaBrutaTests(BaseTestCase):
    """Ataque: tentar muitas senhas até acertar."""

    def tentar(self, senha, email="aluno@ceti.br"):
        return self.client.post(reverse("login"), {"email": email, "senha": senha})

    def test_bloqueia_depois_de_5_erros_mesmo_com_a_senha_certa(self):
        for i in range(5):
            self.tentar(f"errada{i}")
        r = self.tentar("Senha#12345")
        self.assertEqual(r.status_code, 200)  # não entrou
        self.assertContains(r, "Muitas tentativas")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_maiusculas_e_espacos_nao_driblam_o_bloqueio(self):
        for i, email in enumerate(["aluno@ceti.br", "ALUNO@ceti.br", " Aluno@Ceti.br ", "aluno@CETI.BR", "aluno@ceti.br"]):
            self.tentar(f"errada{i}", email=email)
        self.assertContains(self.tentar("Senha#12345"), "Muitas tentativas")

    def test_admin_tambem_e_protegido(self):
        for i in range(5):
            self.client.post(reverse("admin:login"), {"username": "bib@ceti.br", "password": f"errada{i}"})
        r = self.client.post(reverse("admin:login"), {"username": "bib@ceti.br", "password": "Senha#12345"})
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(r.status_code, 200)

    def test_poucos_erros_nao_bloqueiam_e_acerto_zera_a_contagem(self):
        for i in range(4):
            self.tentar(f"errada{i}")
        self.assertEqual(self.tentar("Senha#12345").status_code, 302)
        self.client.post(reverse("sair"))
        for i in range(4):
            self.tentar(f"errada{i}")
        self.assertEqual(self.tentar("Senha#12345").status_code, 302)

    def test_bloqueio_de_um_aluno_nao_afeta_outro(self):
        for i in range(5):
            self.tentar(f"errada{i}")
        self.assertEqual(self.tentar("Senha#12345", email="bib@ceti.br").status_code, 302)

    def test_email_inexistente_tem_a_mesma_resposta(self):
        r1 = self.tentar("errada", email="ninguem@ceti.br")
        r2 = self.tentar("errada")
        self.assertContains(r1, "E-mail ou senha incorretos.")
        self.assertContains(r2, "E-mail ou senha incorretos.")


class AcessoIndevidoTests(BaseTestCase):
    """Ataque: usar o que é de outra pessoa ou de outro perfil."""

    def setUp(self):
        super().setUp()
        self.outro = Usuario.objects.create_user("outro@ceti.br", "Senha#12345", nome="Outro Aluno")
        self.emp_do_outro = Emprestimo.objects.create(livro=self.livro, usuario=self.outro)

    def test_aluno_nao_renova_nem_avalia_emprestimo_de_outro(self):
        self.entrar("aluno@ceti.br")
        self.assertEqual(self.client.post(reverse("renovar", args=[self.emp_do_outro.pk])).status_code, 404)
        self.emp_do_outro.data_devolucao = self.emp_do_outro.data_emprestimo
        self.emp_do_outro.save()
        self.assertEqual(self.client.post(reverse("avaliar", args=[self.emp_do_outro.pk]), {"avaliacao": 1}).status_code, 404)

    def test_aluno_nao_usa_a_api_do_balcao(self):
        self.entrar("aluno@ceti.br")
        r = operar(self.client, acao="devolver", uid="5687ebc2")
        self.assertIn(r.status_code, (302, 403))
        self.assertTrue(Emprestimo.objects.filter(pk=self.emp_do_outro.pk, data_devolucao__isnull=True).exists())

    def test_visitante_sem_login_nao_entra_em_nada_restrito(self):
        c = Client()
        for nome in ("balcao", "painel", "painel_livros", "painel_alunos", "painel_emprestimos",
                     "painel_categorias", "emprestimos"):
            r = c.get(reverse(nome))
            self.assertEqual(r.status_code, 302, nome)
            self.assertTrue(r["Location"].startswith(reverse("login")), nome)
        self.assertIn(operar(c, acao="emprestar", uid="5687ebc2", aluno=self.aluno.pk).status_code, (302, 403))

    def test_aluno_nao_entra_no_admin(self):
        self.entrar("aluno@ceti.br")
        r = self.client.get(reverse("admin:index"))
        self.assertEqual(r.status_code, 302)

    def test_conta_desativada_nao_entra(self):
        self.outro.is_active = False
        self.outro.save()
        r = self.client.post(reverse("login"), {"email": "outro@ceti.br", "senha": "Senha#12345"})
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_bibliotecario_nao_promove_aluno_a_administrador(self):
        self.entrar("bib@ceti.br")
        self.client.post(reverse("painel_aluno_editar", args=[self.aluno.pk]), {
            "nome": "Aluno Teste", "email": "aluno@ceti.br", "matricula": "2024001", "serie": "1",
            "is_active": "on", "is_staff": "on", "is_superuser": "on", "groups": "1", "senha": ""})
        self.aluno.refresh_from_db()
        self.assertFalse(self.aluno.is_staff or self.aluno.is_superuser or self.aluno.groups.exists())


class TarefaLembretesTests(BaseTestCase):
    """Ataque: disparar e-mails em massa chamando a tarefa diária."""

    @override_settings(CRON_SECRET="segredo-certo")
    def test_sem_chave_ou_com_chave_errada(self):
        url = reverse("tarefa_lembretes")
        self.assertEqual(self.client.get(url).status_code, 401)
        self.assertEqual(self.client.get(url, HTTP_AUTHORIZATION="Bearer errado").status_code, 401)
        self.assertEqual(self.client.get(url, HTTP_AUTHORIZATION="Bearer ").status_code, 401)

    @override_settings(CRON_SECRET="")
    def test_sem_chave_configurada_ninguem_dispara(self):
        self.assertEqual(self.client.get(reverse("tarefa_lembretes"), HTTP_AUTHORIZATION="Bearer ").status_code, 401)


class FormularioForjadoTests(BaseTestCase):
    """Ataque: enviar formulário a partir de outro site (CSRF)."""

    def test_post_sem_token_csrf_e_recusado(self):
        c = Client(enforce_csrf_checks=True)
        # recusado: volta ao login com um aviso (usuarios.views.falha_csrf) e NÃO entra na conta
        r = c.post(reverse("login"), {"email": "aluno@ceti.br", "senha": "Senha#12345"})
        self.assertRedirects(r, reverse("login"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", c.session)
        c.login(email="bib@ceti.br", password="Senha#12345")
        self.assertEqual(operar(c, acao="emprestar", uid="5687ebc2", aluno=self.aluno.pk).status_code, 403)

    def test_login_troca_a_sessao(self):
        self.client.get(reverse("login"))
        self.client.session.save()
        antes = self.client.session.session_key
        self.client.post(reverse("login"), {"email": "aluno@ceti.br", "senha": "Senha#12345"})
        self.assertNotEqual(antes, self.client.session.session_key)


class UploadMaliciosoTests(BaseTestCase):
    """Ataque: enviar uma página HTML com script disfarçada de foto de capa."""

    def test_arquivo_que_nao_e_imagem_e_recusado(self):
        self.entrar("bib@ceti.br")
        falso = SimpleUploadedFile("capa.jpg", b"<html><script>alert(1)</script></html>", content_type="image/jpeg")
        r = self.client.post(reverse("painel_livro_novo"), {
            "nome": "Livro X", "autor": "Autor", "categoria": self.cat.pk, "idioma": "PT-BR",
            "edicao": 1, "data_publicacao": "2020-01-01", "img": falso})
        self.assertEqual(r.status_code, 200)
        self.assertIn("img", r.context["form"].errors)


class DesbloqueioTests(BaseTestCase):
    def test_senha_nova_pelo_painel_desfaz_o_bloqueio(self):
        for i in range(5):
            self.client.post(reverse("login"), {"email": "aluno@ceti.br", "senha": f"errada{i}"})
        bib = Client()
        bib.login(email="bib@ceti.br", password="Senha#12345")
        bib.post(reverse("painel_aluno_editar", args=[self.aluno.pk]), {
            "nome": "Aluno Teste", "email": "aluno@ceti.br", "matricula": "2024001", "serie": "1",
            "is_active": "on", "senha": "girafa4827"})
        r = self.client.post(reverse("login"), {"email": "aluno@ceti.br", "senha": "girafa4827"})
        self.assertEqual(r.status_code, 302)

    def test_bloqueio_acaba_depois_do_prazo(self):
        from datetime import timedelta
        from unittest import mock

        from django.utils import timezone
        for i in range(5):
            self.client.post(reverse("login"), {"email": "aluno@ceti.br", "senha": f"errada{i}"})
        depois = timezone.now() + timedelta(minutes=16)
        with mock.patch("django.utils.timezone.now", return_value=depois):
            r = self.client.post(reverse("login"), {"email": "aluno@ceti.br", "senha": "Senha#12345"})
        self.assertEqual(r.status_code, 302)

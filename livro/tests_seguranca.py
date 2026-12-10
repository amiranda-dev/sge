"""Testes de invasão (pentest) do site: SQL injection, XSS, CSRF, controle de acesso e
cadastro malicioso. Rodam no banco de TESTE (descartável), nunca no db.sqlite3.

Rodar só estes:  python manage.py test livro.tests_seguranca
"""
import json

from django.db import connection
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from usuarios.models import Usuario

from .models import Emprestimo, Livro
from .tests import BaseTestCase, operar

# Payloads clássicos de SQL injection (cada um tenta "escapar" da consulta de um jeito).
SQLI = [
    "' OR '1'='1",
    "' OR 1=1 --",
    "1 OR 1=1",
    "1; DROP TABLE livro_livro; --",
    "' UNION SELECT password, email FROM usuarios_usuario --",
    "1' AND SLEEP(5) --",
    "%' OR '%'='",
    "\") OR (\"1\"=\"1",
    "0x31",
    "-1",
]


class SqlInjectionTests(BaseTestCase):
    def assertBancoIntacto(self):
        """As tabelas continuam existindo e com os mesmos dados."""
        tabelas = connection.introspection.table_names()
        for t in ("livro_livro", "livro_emprestimo", "usuarios_usuario", "livro_categoria"):
            self.assertIn(t, tabelas)
        self.assertEqual(Livro.objects.count(), 2)
        self.assertEqual(Usuario.objects.count(), 2)

    def test_busca_e_filtros_do_acervo_e_do_painel(self):
        self.entrar("bib@ceti.br")
        for p in SQLI:
            r = self.client.get(reverse("home"), {"categoria": p})
            self.assertEqual(r.status_code, 200, p)
            for params in ({"q": p}, {"categoria": p}, {"situacao": p}):
                r = self.client.get(reverse("painel_livros"), params)
                self.assertEqual(r.status_code, 200, (params, p))
            # a busca trata o payload como texto: não “acha tudo”
            r = self.client.get(reverse("painel_livros"), {"q": p})
            self.assertNotContains(r, "Python 3", msg_prefix=p)
        self.assertBancoIntacto()

    def test_login_nao_e_burlado(self):
        from usuarios import limite_login
        for p in SQLI:
            limite_login.limpar("aluno@ceti.br")  # aqui o alvo é SQL injection, não força bruta
            r = self.client.post(reverse("login"), {"email": f"{p}@x.com", "senha": p})
            self.assertEqual(r.status_code, 200, p)  # continua na tela de login
            r = self.client.post(reverse("login"), {"email": "aluno@ceti.br", "senha": p})
            self.assertContains(r, "E-mail ou senha incorretos", msg_prefix=p)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_api_do_balcao_rejeita_payloads_sem_erro_500(self):
        self.entrar("bib@ceti.br")
        for p in SQLI:
            for corpo in (
                {"acao": "emprestimo", "usuario_id": p, "livro_id": self.sem_tag.pk},
                {"acao": "emprestimo", "usuario_id": self.aluno.pk, "livro_id": p},
                {"acao": "emprestimo", "usuario_id": self.aluno.pk, "uid_livro": p},
                {"acao": "emprestimo", "usuario_id": self.aluno.pk, "uid_livro": "5687ebc2", "livro_id": p},
                {"acao": "devolucao", "livro_id": p},
                {"acao": p, "livro_id": self.sem_tag.pk},
            ):
                r = operar(self.client, **corpo)
                self.assertIn(r.status_code, (400, 404, 409), (corpo, r.status_code))
                self.assertFalse(r.json()["ok"])
        self.assertFalse(Emprestimo.objects.exists())
        self.assertBancoIntacto()

    def test_api_do_balcao_com_tipos_estranhos(self):
        """Listas, objetos, números gigantes e JSON quebrado não podem derrubar o servidor."""
        self.entrar("bib@ceti.br")
        for valor in ([1, 2], {"$gt": 0}, 10**30, -5, None, True, 1.5):
            for corpo in ({"acao": "emprestimo", "usuario_id": valor, "livro_id": self.sem_tag.pk},
                          {"acao": "emprestimo", "usuario_id": self.aluno.pk, "livro_id": valor},
                          {"acao": "devolucao", "livro_id": valor}):
                r = operar(self.client, **corpo)
                self.assertIn(r.status_code, (400, 404, 409), (corpo, r.status_code))
        for bruto in (b"nao e json", b"[1,2,3]", b'"texto"', b"null"):
            r = self.client.post(reverse("api_balcao"), bruto, content_type="application/json")
            self.assertEqual(r.status_code, 400, bruto)
        self.assertFalse(Emprestimo.objects.exists())

    def test_avaliacao_com_payload(self):
        self.entrar("aluno@ceti.br")
        from django.utils import timezone
        emp = Emprestimo.objects.create(livro=self.livro, usuario=self.aluno, data_devolucao=timezone.now())
        for p in SQLI:
            r = self.client.post(reverse("avaliar", args=[emp.pk]), {"avaliacao": p})
            self.assertEqual(r.status_code, 302, p)
        emp.refresh_from_db()
        self.assertIsNone(emp.avaliacao)

    @override_settings(CADASTRO_PELO_ALUNO=True)
    def test_cadastro_guarda_payload_como_texto(self):
        p = "Robert'); DROP TABLE usuarios_usuario;--"
        r = self.client.post(reverse("cadastro"), {"nome": p, "email": "bobby@ceti.br", "senha": "Segura#98765",
                                                   "matricula": "2024777", "serie": "1", "turma": "A"})
        self.assertRedirects(r, reverse("login"))
        self.assertEqual(Usuario.objects.get(email="bobby@ceti.br").nome, p)  # salvo literalmente
        self.assertIn("usuarios_usuario", connection.introspection.table_names())


class OutrosAtaquesTests(BaseTestCase):
    def test_xss_no_nome_do_aluno_e_do_livro_sai_escapado(self):
        xss = '<script>alert("xss")</script>'
        self.aluno.nome = xss
        self.aluno.save()
        Livro.objects.create(nome=xss, autor=xss, categoria=self.cat)
        self.entrar("bib@ceti.br")
        for url in (reverse("balcao"), reverse("painel_livros"), reverse("home")):
            r = self.client.get(url)
            self.assertNotContains(r, xss, msg_prefix=url)
            self.assertContains(r, "&lt;script&gt;", msg_prefix=url)

    @override_settings(CADASTRO_PELO_ALUNO=True)
    def test_cadastro_nao_vira_administrador(self):
        self.client.post(reverse("cadastro"), {
            "nome": "Esperto", "email": "esperto@ceti.br", "senha": "Segura#98765",
            "matricula": "2024555", "serie": "1", "turma": "A",
            "is_staff": "on", "is_superuser": "on", "groups": "1"})
        u = Usuario.objects.get(email="esperto@ceti.br")
        self.assertFalse(u.is_staff or u.is_superuser or u.groups.exists())

    def test_api_exige_csrf(self):
        c = Client(enforce_csrf_checks=True)
        c.login(email="bib@ceti.br", password="Senha#12345")
        r = c.post(reverse("api_balcao"), json.dumps({"acao": "emprestimo", "usuario_id": self.aluno.pk,
                                                      "livro_id": self.sem_tag.pk}), content_type="application/json")
        self.assertEqual(r.status_code, 403)
        self.assertFalse(Emprestimo.objects.exists())

    def test_visitante_e_aluno_nao_operam_o_balcao_nem_o_painel(self):
        r = operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk, livro_id=self.sem_tag.pk)
        self.assertEqual(r.status_code, 302)  # visitante vai para o login
        self.entrar("aluno@ceti.br")
        r = operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk, livro_id=self.sem_tag.pk)
        self.assertEqual(r.status_code, 403)
        r = self.client.post(reverse("painel_livro_excluir", args=[self.sem_tag.pk]))
        self.assertRedirects(r, reverse("home"))
        self.assertTrue(Livro.objects.filter(pk=self.sem_tag.pk).exists())
        self.assertFalse(Emprestimo.objects.exists())

    def test_emprestar_para_bibliotecario_ou_inexistente_e_recusado(self):
        self.entrar("bib@ceti.br")
        for uid in (self.bib.pk, 999999):
            r = operar(self.client, acao="emprestimo", usuario_id=uid, livro_id=self.sem_tag.pk)
            self.assertEqual(r.status_code, 400)
        self.assertFalse(Emprestimo.objects.exists())

    def test_aluno_nao_avalia_emprestimo_de_outro(self):
        outro = Usuario.objects.create_user("o2@ceti.br", "Senha#12345", nome="Outro")
        from django.utils import timezone
        emp = Emprestimo.objects.create(livro=self.livro, usuario=outro, data_devolucao=timezone.now())
        self.entrar("aluno@ceti.br")
        r = self.client.post(reverse("avaliar", args=[emp.pk]), {"avaliacao": "1"})
        self.assertEqual(r.status_code, 404)


class PrivacidadeHistoricoTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        from django.utils import timezone
        self.colega = Usuario.objects.create_user("colega@ceti.br", "Senha#12345", nome="Colega Secreto")
        Emprestimo.objects.create(livro=self.livro, usuario=self.colega, data_devolucao=timezone.now(), avaliacao=5)
        Emprestimo.objects.create(livro=self.livro, usuario=self.aluno, data_devolucao=timezone.now())

    def test_aluno_nao_ve_nome_de_outros_leitores(self):
        self.entrar("aluno@ceti.br")
        r = self.client.get(reverse("detalhe", args=[self.livro.pk]))
        self.assertNotContains(r, "Colega Secreto")   # nem no código da página
        self.assertContains(r, "Outro leitor")
        self.assertContains(r, "Você")
        self.assertContains(r, "★★★★★")               # avaliação continua visível

    def test_bibliotecario_ve_os_nomes(self):
        self.entrar("bib@ceti.br")
        r = self.client.get(reverse("detalhe", args=[self.livro.pk]))
        self.assertContains(r, "Colega Secreto")
        self.assertContains(r, "Aluno Teste")
        self.assertNotContains(r, "Outro leitor")

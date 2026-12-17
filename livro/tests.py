import json
from datetime import date, timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth.models import Group
from django.core import mail
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from usuarios.models import Usuario

from .models import Categoria, Emprestimo, Livro
from .prazos import calcular_prazo, fim_do_dia


def operar(client, **dados):
    return client.post(reverse("api_balcao"), json.dumps(dados), content_type="application/json")


class BaseTestCase(TestCase):
    def setUp(self):
        self.cat = Categoria.objects.create(nome="Python")
        self.livro = Livro.objects.create(nome="Python 3", autor="Eric Matthes", categoria=self.cat, idtag="5687ebc2")
        self.sem_tag = Livro.objects.create(nome="Django", autor="Jake", categoria=self.cat)
        self.aluno = Usuario.objects.create_user("aluno@ceti.br", "Senha#12345", nome="Aluno Teste")
        self.bib = Usuario.objects.create_user("bib@ceti.br", "Senha#12345", nome="Bibliotecária", is_staff=True)
        self.bib.groups.add(Group.objects.get(name="Bibliotecário"))

    def entrar(self, email):
        self.assertTrue(self.client.login(email=email, password="Senha#12345"))


@override_settings(CADASTRO_PELO_ALUNO=True)
class CadastroTests(BaseTestCase):
    def test_cadastro_envia_email_e_criptografa_senha(self):
        mail.outbox.clear()
        r = self.client.post(reverse("cadastro"), {"nome": "Ana", "email": "ana@ceti.br", "senha": "Segura#98765", "serie": "2", "turma": "b"})
        self.assertRedirects(r, reverse("login"))
        u = Usuario.objects.get(email="ana@ceti.br")
        self.assertNotEqual(u.password, "Segura#98765")
        self.assertTrue(u.check_password("Segura#98765"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["ana@ceti.br"])
        self.assertIn("Cadastro realizado", mail.outbox[0].subject)

    def test_cadastro_nao_quebra_se_o_email_falhar(self):
        with mock.patch("livro.emails.send_mail", side_effect=OSError("smtp fora do ar")):
            r = self.client.post(reverse("cadastro"), {"nome": "Bia", "email": "bia@ceti.br", "senha": "Segura#98765", "serie": "2", "turma": "b"})
        self.assertRedirects(r, reverse("login"))
        self.assertTrue(Usuario.objects.filter(email="bia@ceti.br").exists())

    def test_email_com_maiuscula_consegue_entrar_e_nao_duplica(self):
        dados = {"nome": "Caio", "email": "Caio.Silva@Gmail.com", "senha": "Segura#98765",
                 "serie": "1", "turma": "a"}
        self.assertRedirects(self.client.post(reverse("cadastro"), dados), reverse("login"))
        self.assertTrue(Usuario.objects.filter(email="caio.silva@gmail.com").exists())
        r = self.client.post(reverse("login"), {"email": "CAIO.SILVA@gmail.com", "senha": "Segura#98765"})
        self.assertRedirects(r, reverse("home"))
        self.client.post(reverse("sair"))
        r = self.client.post(reverse("cadastro"), dict(dados, email="caio.silva@GMAIL.com", ))
        self.assertContains(r, "Este e-mail já está cadastrado.")

    def test_conta_antiga_com_maiuscula_no_email_entra(self):
        Usuario.objects.create_user("Antigo@ceti.br", "Senha#12345", nome="Antigo")
        r = self.client.post(reverse("login"), {"email": "antigo@ceti.br", "senha": "Senha#12345"})
        self.assertRedirects(r, reverse("home"))

    def test_senha_parecida_com_o_email_e_recusada(self):
        r = self.client.post(reverse("cadastro"), {"nome": "Joaquim Pereira", "email": "joaquimpereira@ceti.br",
                                                   "senha": "joaquimpereira",
                                                   "serie": "1", "turma": "a"})
        self.assertFalse(Usuario.objects.filter(email="joaquimpereira@ceti.br").exists())
        self.assertContains(r, "parecida")

    def test_bibliotecario_sem_staff_nao_aparece_como_aluno(self):
        outro = Usuario.objects.create_user("aux@ceti.br", "Senha#12345", nome="Auxiliar Biblioteca")
        outro.groups.add(Group.objects.get(name="Bibliotecário"))
        self.entrar("bib@ceti.br")
        self.assertNotContains(self.client.get(reverse("balcao")), "Auxiliar Biblioteca")
        r = operar(self.client, acao="emprestimo", usuario_id=outro.pk, livro_id=Livro.objects.first().pk)
        self.assertEqual(r.status_code, 400)

    def test_login_e_acesso_protegido(self):
        self.assertEqual(self.client.get(reverse("home")).status_code, 302)
        r = self.client.post(reverse("login"), {"email": "aluno@ceti.br", "senha": "Senha#12345"})
        self.assertRedirects(r, reverse("home"))
        self.assertContains(self.client.get(reverse("home")), "Python 3")


class BalcaoTests(BaseTestCase):
    def test_emprestimo_por_etiqueta_grava_prazo_e_envia_email(self):
        self.entrar("bib@ceti.br")
        mail.outbox.clear()
        r = operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk, uid_livro="56:87:EB:C2")
        self.assertEqual(r.status_code, 200, r.content)
        self.livro.refresh_from_db()
        self.assertTrue(self.livro.emprestado)
        self.assertEqual(self.livro.usuario, self.aluno)
        emp = Emprestimo.objects.get()
        self.assertEqual(emp.registrado_por, self.bib)
        # 7 dias, ajustado para dia útil, valendo até o fim do dia
        prazo = timezone.localtime(emp.data_prevista)
        self.assertEqual(emp.data_prevista, calcular_prazo(emp.data_emprestimo))
        self.assertGreaterEqual((prazo.date() - timezone.localtime(emp.data_emprestimo).date()).days, 7)
        self.assertLess(prazo.weekday(), 5)
        self.assertEqual((prazo.hour, prazo.minute), (23, 59))
        self.assertEqual(len(mail.outbox), 1)
        corpo = mail.outbox[0].body
        self.assertEqual(mail.outbox[0].to, ["aluno@ceti.br"])
        self.assertIn("Python 3", corpo)
        self.assertIn(timezone.localtime(emp.data_prevista).strftime("%d/%m/%Y"), corpo)

    def test_emprestimo_pela_lista_sem_etiqueta(self):
        self.entrar("bib@ceti.br")
        r = operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk, livro_id=self.sem_tag.pk)
        self.assertEqual(r.status_code, 200, r.content)
        self.sem_tag.refresh_from_db()
        self.assertTrue(self.sem_tag.emprestado)

    def test_email_falho_nao_desfaz_emprestimo_e_avisa(self):
        self.entrar("bib@ceti.br")
        with mock.patch("livro.emails.send_mail", side_effect=OSError("x")):
            r = operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk, livro_id=self.livro.pk)
        self.assertEqual(r.status_code, 200)
        self.assertIn("e-mail", r.json()["aviso"])
        self.assertEqual(Emprestimo.objects.count(), 1)

    def test_nao_empresta_livro_ja_emprestado(self):
        self.entrar("bib@ceti.br")
        operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk, livro_id=self.livro.pk)
        r = operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk, livro_id=self.livro.pk)
        self.assertEqual(r.status_code, 409)
        self.assertEqual(Emprestimo.objects.count(), 1)

    def test_devolucao_por_etiqueta(self):
        self.entrar("bib@ceti.br")
        operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk, livro_id=self.livro.pk)
        r = operar(self.client, acao="devolucao", uid_livro="5687ebc2")
        self.assertEqual(r.status_code, 200, r.content)
        self.livro.refresh_from_db()
        self.assertFalse(self.livro.emprestado)
        self.assertIsNone(self.livro.usuario)
        self.assertIsNotNone(Emprestimo.objects.get().data_devolucao)
        # devolver de novo não funciona
        self.assertEqual(operar(self.client, acao="devolucao", uid_livro="5687ebc2").status_code, 409)

    def test_devolucao_envia_email_no_prazo_e_com_atraso(self):
        self.entrar("bib@ceti.br")
        operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk, livro_id=self.livro.pk)
        mail.outbox.clear()
        operar(self.client, acao="devolucao", uid_livro="5687ebc2")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["aluno@ceti.br"])
        self.assertIn("Devolução registrada", mail.outbox[0].subject)
        self.assertIn("“Python 3”", mail.outbox[0].body)
        self.assertIn("no prazo", mail.outbox[0].body)
        # segundo empréstimo, devolvido 3 dias depois do prazo
        operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk, livro_id=self.livro.pk)
        Emprestimo.objects.filter(data_devolucao__isnull=True).update(
            data_prevista=fim_do_dia(timezone.localdate() - timedelta(days=3)))
        mail.outbox.clear()
        operar(self.client, acao="devolucao", uid_livro="5687ebc2")
        self.assertIn("Devolvido com 3 dias de atraso", mail.outbox[0].body)

    def test_devolucao_vale_mesmo_se_o_email_falhar(self):
        self.entrar("bib@ceti.br")
        operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk, livro_id=self.livro.pk)
        with mock.patch("livro.emails.send_mail", side_effect=OSError("smtp fora do ar")):
            r = operar(self.client, acao="devolucao", uid_livro="5687ebc2")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["aviso"], "O e-mail para o aluno não pôde ser enviado.")
        self.assertIsNotNone(Emprestimo.objects.get().data_devolucao)

    def test_erros_de_entrada(self):
        self.entrar("bib@ceti.br")
        self.assertEqual(operar(self.client, acao="emprestimo", livro_id=self.livro.pk).status_code, 400)  # sem aluno
        self.assertEqual(operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk, uid_livro="aabbccdd").status_code, 404)
        self.assertEqual(operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk, uid_livro="zzz").status_code, 400)
        self.assertEqual(operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk).status_code, 400)
        self.assertEqual(operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk, livro_id="abc").status_code, 400)  # id não numérico
        self.assertEqual(operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk, livro_id=999999).status_code, 404)
        self.assertEqual(operar(self.client, acao="outra").status_code, 400)
        # não empresta para outro bibliotecário nem usuário inexistente
        self.assertEqual(operar(self.client, acao="emprestimo", usuario_id=self.bib.pk, livro_id=self.livro.pk).status_code, 400)
        self.assertEqual(Emprestimo.objects.count(), 0)

    def test_aluno_nao_acessa_balcao_nem_api(self):
        self.entrar("aluno@ceti.br")
        r = operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk, livro_id=self.livro.pk)
        self.assertEqual(r.status_code, 403)
        self.assertRedirects(self.client.get(reverse("balcao")), reverse("home"))
        self.assertNotContains(self.client.get(reverse("home")), "Balcão")
        self.assertEqual(Emprestimo.objects.count(), 0)

    def test_visitante_e_metodo_get(self):
        self.assertEqual(operar(self.client, acao="devolucao").status_code, 302)
        self.entrar("bib@ceti.br")
        self.assertEqual(self.client.get(reverse("api_balcao")).status_code, 405)
        r = self.client.get(reverse("balcao"))
        self.assertContains(r, "Balcão do bibliotecário")
        self.assertContains(r, "Aluno Teste")
        self.assertNotContains(r, "Bibliotecária —")  # staff não aparece na lista de alunos
        self.assertContains(self.client.get(reverse("home")), "Balcão (empréstimo e devolução)")


class LembretesTests(BaseTestCase):
    def novo_emprestimo(self, dias_para_prazo):
        agora = timezone.now()
        return Emprestimo.objects.create(
            livro=self.livro, usuario=self.aluno,
            data_emprestimo=agora - timedelta(days=7 - dias_para_prazo),
            data_prevista=fim_do_dia(timezone.localdate() + timedelta(days=dias_para_prazo)),
        )

    def rodar(self):
        mail.outbox.clear()
        out = StringIO()
        call_command("enviar_lembretes", stdout=out)
        return out.getvalue()

    def test_lembrete_um_dia_antes_e_so_uma_vez(self):
        emp = self.novo_emprestimo(dias_para_prazo=1)
        self.rodar()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("devolução amanhã", mail.outbox[0].subject)
        emp.refresh_from_db()
        self.assertTrue(emp.lembrete_enviado)
        self.rodar()
        self.assertEqual(len(mail.outbox), 0)

    def test_sem_lembrete_quando_falta_muito(self):
        self.novo_emprestimo(dias_para_prazo=5)
        self.rodar()
        self.assertEqual(len(mail.outbox), 0)

    def test_aviso_de_atraso_e_so_uma_vez(self):
        emp = self.novo_emprestimo(dias_para_prazo=-2)
        self.assertTrue(emp.atrasado)
        self.rodar()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("atraso", mail.outbox[0].subject)
        self.rodar()
        self.assertEqual(len(mail.outbox), 0)

    def test_devolvido_nao_recebe_aviso_e_email_falho_tenta_de_novo(self):
        emp = self.novo_emprestimo(dias_para_prazo=-2)
        with mock.patch("livro.emails.send_mail", side_effect=OSError("x")):
            self.rodar()
        emp.refresh_from_db()
        self.assertFalse(emp.atraso_enviado)  # falhou, então tenta no dia seguinte
        self.rodar()
        self.assertEqual(len(mail.outbox), 1)
        emp.data_devolucao = timezone.now()
        emp.atraso_enviado = False
        emp.save()
        self.rodar()
        self.assertEqual(len(mail.outbox), 0)


class TelasTests(BaseTestCase):
    def test_telas_do_aluno_e_avaliacao(self):
        self.entrar("aluno@ceti.br")
        emp = Emprestimo.objects.create(livro=self.livro, usuario=self.aluno)
        for nome, args in [("home", []), ("detalhe", [self.livro.pk]), ("emprestimos", [])]:
            self.assertEqual(self.client.get(reverse(nome, args=args)).status_code, 200, nome)
        self.assertContains(self.client.get(reverse("emprestimos")), "Devolver até")
        # só avalia depois de devolver
        self.client.post(reverse("avaliar", args=[emp.pk]), {"avaliacao": "5"})
        emp.refresh_from_db()
        self.assertIsNone(emp.avaliacao)
        emp.data_devolucao = timezone.now()
        emp.save()
        self.client.post(reverse("avaliar", args=[emp.pk]), {"avaliacao": "4"})
        emp.refresh_from_db()
        self.assertEqual(emp.avaliacao, 4)

    def test_aluno_nao_avalia_emprestimo_de_outro(self):
        outro = Usuario.objects.create_user("o@ceti.br", "Senha#12345", nome="Outro")
        emp = Emprestimo.objects.create(livro=self.livro, usuario=outro, data_devolucao=timezone.now())
        self.entrar("aluno@ceti.br")
        self.assertEqual(self.client.post(reverse("avaliar", args=[emp.pk]), {"avaliacao": "5"}).status_code, 404)

    def test_grupo_bibliotecario_e_admin(self):
        codigos = set(Group.objects.get(name="Bibliotecário").permissions.values_list("codename", flat=True))
        self.assertTrue({"add_livro", "add_emprestimo", "delete_usuario"} <= codigos)
        self.entrar("aluno@ceti.br")
        self.assertEqual(self.client.get("/admin/").status_code, 302)
        self.client.logout()
        self.entrar("bib@ceti.br")
        self.assertEqual(self.client.get("/admin/").status_code, 200)
        self.assertEqual(self.client.get("/admin/livro/livro/").status_code, 200)
        self.assertEqual(self.client.get("/admin/livro/emprestimo/").status_code, 200)


class PainelTests(BaseTestCase):
    def dados_livro(self, **extra):
        dados = {"nome": "Dom Casmurro", "autor": "Machado de Assis", "categoria": self.cat.pk,
                 "data_publicacao": "1899-01-01", "edicao": "1", "idioma": "PT-BR", "idtag": ""}
        dados.update(extra)
        return dados

    def test_aluno_nao_entra_no_painel(self):
        self.entrar("aluno@ceti.br")
        for nome in ["painel", "painel_livros", "painel_livro_novo", "painel_categorias"]:
            self.assertRedirects(self.client.get(reverse(nome)), reverse("home"), msg_prefix=nome)
        self.assertNotContains(self.client.get(reverse("home")), "Painel do bibliotecário")

    def test_telas_do_painel_abrem_para_o_bibliotecario(self):
        self.entrar("bib@ceti.br")
        for nome, args in [("painel", []), ("painel_livros", []), ("painel_livro_novo", []),
                           ("painel_livro_editar", [self.livro.pk]), ("painel_categorias", []),
                           ("painel_categoria_editar", [self.cat.pk])]:
            self.assertEqual(self.client.get(reverse(nome, args=args)).status_code, 200, nome)
        home = self.client.get(reverse("home"))
        self.assertContains(home, reverse("painel"))
        self.assertNotContains(home, "Administração (técnico)")  # /admin só para o técnico

    def test_cadastrar_livro_normaliza_etiqueta(self):
        self.entrar("bib@ceti.br")
        r = self.client.post(reverse("painel_livro_novo"), self.dados_livro(idtag="04:A1:B2:C3:D4:E5:F6"))
        self.assertRedirects(r, reverse("painel_livros"))
        self.assertEqual(Livro.objects.get(nome="Dom Casmurro").idtag, "04a1b2c3d4e5f6")

    def test_etiqueta_repetida_ou_invalida_e_recusada(self):
        self.entrar("bib@ceti.br")
        r = self.client.post(reverse("painel_livro_novo"), self.dados_livro(idtag="5687EBC2"))
        self.assertContains(r, "já está cadastrada no livro")
        r = self.client.post(reverse("painel_livro_novo"), self.dados_livro(idtag="xyz!"))
        self.assertContains(r, "Etiqueta inválida")
        self.assertFalse(Livro.objects.filter(nome="Dom Casmurro").exists())

    def test_editar_livro_mantem_a_propria_etiqueta(self):
        self.entrar("bib@ceti.br")
        r = self.client.post(reverse("painel_livro_editar", args=[self.livro.pk]),
                             self.dados_livro(nome="Python 3 (2ª ed.)", idtag="5687ebc2"))
        self.assertRedirects(r, reverse("painel_livros"))
        self.livro.refresh_from_db()
        self.assertEqual(self.livro.nome, "Python 3 (2ª ed.)")

    def test_busca_e_filtro_de_livros(self):
        self.entrar("bib@ceti.br")
        r = self.client.get(reverse("painel_livros"), {"q": "matthes"})
        self.assertContains(r, "Python 3")
        self.assertNotContains(r, ">Django<")
        r = self.client.get(reverse("painel_livros"), {"situacao": "sem_etiqueta"})
        self.assertContains(r, ">Django<")
        self.assertNotContains(r, "Python 3")
        # os cartões do Painel abrem a lista: completa ("no acervo") e filtrada ("sem etiqueta")
        r = self.client.get(reverse("painel"))
        self.assertRegex(r.content.decode(),
                         r'<a class="card [^>]*href="/[^"]*\?situacao=sem_etiqueta">')
        self.assertRegex(r.content.decode(), rf'<a class="card [^>]*href="{reverse("painel_livros")}">')

    def test_excluir_livro_protege_historico(self):
        self.entrar("bib@ceti.br")
        Emprestimo.objects.create(livro=self.livro, usuario=self.aluno, data_devolucao=timezone.now())
        self.client.post(reverse("painel_livro_excluir", args=[self.livro.pk]))
        self.assertTrue(Livro.objects.filter(pk=self.livro.pk).exists())
        self.client.post(reverse("painel_livro_excluir", args=[self.sem_tag.pk]))
        self.assertFalse(Livro.objects.filter(pk=self.sem_tag.pk).exists())

    def test_categorias(self):
        self.entrar("bib@ceti.br")
        self.client.post(reverse("painel_categorias"), {"nome": "  Romance  "})
        romance = Categoria.objects.get(nome="Romance")
        r = self.client.post(reverse("painel_categorias"), {"nome": "python"})
        self.assertContains(r, "Já existe uma categoria")
        # categoria com livros não pode ser excluída
        self.client.post(reverse("painel_categoria_excluir", args=[self.cat.pk]))
        self.assertTrue(Categoria.objects.filter(pk=self.cat.pk).exists())
        self.client.post(reverse("painel_categoria_editar", args=[romance.pk]), {"nome": "Romances"})
        romance.refresh_from_db()
        self.assertEqual(romance.nome, "Romances")
        self.client.post(reverse("painel_categoria_excluir", args=[romance.pk]))
        self.assertFalse(Categoria.objects.filter(pk=romance.pk).exists())


class SiteDoAlunoTests(BaseTestCase):
    def test_aside_de_categorias_filtra_os_livros(self):
        outra = Categoria.objects.create(nome="Romance")
        Livro.objects.create(nome="Dom Casmurro", autor="Machado", categoria=outra)
        Categoria.objects.create(nome="Vazia")  # sem livros: não aparece no aside
        self.entrar("aluno@ceti.br")
        r = self.client.get(reverse("home"))
        self.assertContains(r, "Romance")
        self.assertNotContains(r, "Vazia")
        self.assertContains(r, "Dom Casmurro")
        self.assertContains(r, "Python 3")
        r = self.client.get(reverse("home"), {"categoria": outra.pk})
        self.assertContains(r, "Dom Casmurro")
        self.assertNotContains(r, "Python 3")
        # categoria inexistente ou inválida mostra todos
        self.assertContains(self.client.get(reverse("home"), {"categoria": "abc"}), "Python 3")

    def test_nome_do_site_para_aluno_e_bibliotecario(self):
        self.entrar("aluno@ceti.br")
        r = self.client.get(reverse("home"))
        self.assertContains(r, "Biblioteca Virtual CETI Didácio Silva")
        self.assertNotContains(r, "Sistema de Gerenciamento de Bibliotecas")
        self.client.logout()
        self.assertContains(self.client.get(reverse("login")), "Biblioteca Virtual CETI Didácio Silva")
        self.entrar("bib@ceti.br")
        r = self.client.get(reverse("home"))
        self.assertContains(r, "Sistema de Gerenciamento de Bibliotecas - SGE")
        self.assertNotContains(r, "Biblioteca Virtual")


class RedirecionamentoTests(BaseTestCase):
    def test_bibliotecario_entra_direto_no_painel(self):
        r = self.client.post(reverse("login"), {"email": "bib@ceti.br", "senha": "Senha#12345"})
        self.assertRedirects(r, reverse("painel"))
        # já logado, abrir a tela de login também leva ao painel
        self.assertRedirects(self.client.get(reverse("login")), reverse("painel"))

    def test_aluno_continua_indo_para_o_acervo(self):
        r = self.client.post(reverse("login"), {"email": "aluno@ceti.br", "senha": "Senha#12345"})
        self.assertRedirects(r, reverse("home"))

    def test_next_externo_e_ignorado(self):
        r = self.client.post(reverse("login") + "?next=https://site-malicioso.com/",
                             {"email": "aluno@ceti.br", "senha": "Senha#12345"})
        self.assertRedirects(r, reverse("home"))
        self.client.logout()
        r = self.client.post(reverse("login") + "?next=" + reverse("emprestimos"),
                             {"email": "aluno@ceti.br", "senha": "Senha#12345"})
        self.assertRedirects(r, reverse("emprestimos"))

    def test_mensagem_do_balcao_aparece_no_painel(self):
        self.entrar("bib@ceti.br")
        r = operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk, uid_livro="5687ebc2")
        self.assertTrue(r.json()["ok"])
        self.assertContains(self.client.get(reverse("painel")), "emprestado a Aluno Teste")
        self.assertContains(self.client.get(reverse("balcao")), reverse("painel"))
        self.assertContains(self.client.get(reverse("balcao")), "livro/balcao.js?v=")  # evita cache antigo


class ConferenciaLivroTests(BaseTestCase):
    """Etiqueta lida × livro escolhido na lista (o caso “escolhi Nossa Senhora, li Glórias de Maria”)."""

    def setUp(self):
        super().setUp()
        self.outro = Livro.objects.create(nome="Nossa Senhora", autor="Nelson", categoria=self.cat, idtag="aabbccdd")
        self.entrar("bib@ceti.br")

    def test_emprestimo_com_livro_errado_nao_registra(self):
        mail.outbox.clear()
        r = operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk,
                   livro_id=self.outro.pk, uid_livro="5687ebc2")  # escolheu “Nossa Senhora”, leu “Python 3”
        self.assertEqual(r.status_code, 409)
        self.assertIn("Livro errado", r.json()["erro"])
        self.assertIn("Python 3", r.json()["erro"])
        self.assertIn("Nossa Senhora", r.json()["erro"])
        self.assertFalse(Emprestimo.objects.exists())
        self.livro.refresh_from_db(); self.outro.refresh_from_db()
        self.assertFalse(self.livro.emprestado)
        self.assertFalse(self.outro.emprestado)
        self.assertEqual(len(mail.outbox), 0)

    def test_emprestimo_com_livro_certo_registra(self):
        r = operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk,
                   livro_id=self.outro.pk, uid_livro="AA:BB:CC:DD")
        self.assertEqual(r.status_code, 200, r.content)
        self.outro.refresh_from_db()
        self.assertTrue(self.outro.emprestado)

    def test_devolucao_com_livro_errado_nao_registra(self):
        operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk, uid_livro="5687ebc2")
        operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk, uid_livro="aabbccdd")
        r = operar(self.client, acao="devolucao", livro_id=self.outro.pk, uid_livro="5687ebc2")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(Emprestimo.objects.filter(data_devolucao__isnull=True).count(), 2)

    def test_so_etiqueta_continua_funcionando(self):
        r = operar(self.client, acao="emprestimo", usuario_id=self.aluno.pk, uid_livro="aabbccdd")
        self.assertEqual(r.status_code, 200, r.content)


@override_settings(CADASTRO_PELO_ALUNO=True)
class DadosEscolaresTests(BaseTestCase):
    def dados(self, **extra):
        d = {"nome": "Caio", "email": "caio@ceti.br", "senha": "Segura#98765",
             "serie": "3", "turma": " a "}
        d.update(extra)
        return d

    def test_cadastro_salva_serie_sem_turma(self):
        r = self.client.post(reverse("cadastro"), self.dados())
        self.assertRedirects(r, reverse("login"))
        u = Usuario.objects.get(email="caio@ceti.br")
        self.assertEqual((u.serie, u.turma), ("3", ""))  # turma enviada é ignorada
        self.assertEqual(u.serie_turma, "3ª série")
        self.assertEqual(u.serie_turma_curta, "3ª")

    def test_campos_escolares_sao_obrigatorios(self):
        r = self.client.post(reverse("cadastro"), self.dados(serie="", turma=""))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Usuario.objects.filter(email="caio@ceti.br").exists())
        self.assertEqual(set(r.context["form"].errors), {"serie"})

    def test_serie_invalida_e_matricula_nao_e_mais_pedida(self):
        r = self.client.post(reverse("cadastro"), self.dados(serie="9"))
        self.assertIn("serie", r.context["form"].errors)
        r = self.client.get(reverse("cadastro"))
        self.assertNotIn("matricula", r.context["form"].fields)
        self.assertNotContains(r, "atrícula")
        # Mesmo que alguém envie uma matrícula, ela não é guardada (o campo não existe mais).
        self.client.post(reverse("cadastro"), self.dados())
        self.assertFalse(hasattr(Usuario.objects.get(email="caio@ceti.br"), "matricula"))

    def test_topo_mostra_serie_e_balcao_mostra_serie(self):
        self.aluno.serie, self.aluno.turma = "1", "c"
        self.aluno.save()
        self.entrar("aluno@ceti.br")
        r = self.client.get(reverse("home"))
        self.assertContains(r, "1ª série")
        self.assertNotContains(r, "Turma C")
        self.client.logout()
        self.entrar("bib@ceti.br")
        r = self.client.get(reverse("balcao"))
        self.assertContains(r, "Aluno Teste — 1ª — aluno@ceti.br")
        self.assertNotContains(r, "mat.")

    def test_bibliotecario_e_usuarios_antigos_sem_dados_escolares(self):
        self.entrar("bib@ceti.br")
        self.assertNotContains(self.client.get(reverse("home")), "Turma")
        self.bib.refresh_from_db()
        self.assertEqual(self.bib.serie_turma, "")


class DiasUteisTests(TestCase):
    """Prazo de 7 dias; se cair em fim de semana ou feriado, vai para o próximo dia útil."""

    def prazo(self, ano, mes, dia):
        from datetime import datetime
        inicio = timezone.make_aware(datetime(ano, mes, dia, 10, 0))
        return timezone.localtime(calcular_prazo(inicio)).date()

    def test_dia_util_normal(self):
        from datetime import date
        self.assertEqual(self.prazo(2026, 3, 2), date(2026, 3, 9))    # seg → seg

    def test_sabado_e_domingo_vao_para_segunda(self):
        from datetime import date
        self.assertEqual(self.prazo(2026, 3, 7), date(2026, 3, 16))   # sáb+7 = sáb → seg
        self.assertEqual(self.prazo(2026, 3, 8), date(2026, 3, 16))   # dom+7 = dom → seg

    def test_feriados_nacionais_estadual_e_sexta_santa(self):
        from datetime import date
        self.assertEqual(self.prazo(2026, 4, 14), date(2026, 4, 22))  # 21/04 Tiradentes (ter) → qua
        self.assertEqual(self.prazo(2026, 3, 27), date(2026, 4, 6))   # 03/04 Sexta Santa → seg 06/04
        self.assertEqual(self.prazo(2026, 12, 18), date(2026, 12, 28))  # 25/12 Natal (sex) → seg
        self.assertEqual(self.prazo(2026, 10, 12), date(2026, 10, 20))  # 19/10 Dia do Piauí (seg) → ter

    def test_feriados_extras_do_settings(self):
        from datetime import date
        with self.settings(FERIADOS_EXTRAS=["09/03/2026"]):
            self.assertEqual(self.prazo(2026, 3, 2), date(2026, 3, 10))

    def test_pascoa(self):
        from datetime import date

        from .prazos import pascoa
        self.assertEqual(pascoa(2025), date(2025, 4, 20))
        self.assertEqual(pascoa(2026), date(2026, 4, 5))
        self.assertEqual(pascoa(2027), date(2027, 3, 28))


class RenovacaoTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.emp = Emprestimo.objects.create(livro=self.livro, usuario=self.aluno)
        self.liberar()
        self.entrar("aluno@ceti.br")

    def liberar(self):
        """Coloca o prazo no dia de hoje (último dia), quando a renovação está liberada."""
        self.emp.data_prevista = fim_do_dia(timezone.localdate())
        self.emp.save()

    def renovar(self, emp=None):
        return self.client.post(reverse("renovar", args=[(emp or self.emp).pk]))

    def test_tela_mostra_botao_e_contador(self):
        r = self.client.get(reverse("emprestimos"))
        self.assertContains(r, "Renovar por mais 7 dias")
        self.assertContains(r, "Renovações: 0 de 4")

    def test_renova_ate_4_vezes_com_email(self):
        mail.outbox.clear()
        for i in range(1, 5):
            self.liberar()  # cada renovação acontece no fim de um prazo
            r = self.renovar()
            self.assertRedirects(r, reverse("emprestimos"))
            self.emp.refresh_from_db()
            self.assertEqual(self.emp.renovacoes, i)
        self.assertEqual(len(mail.outbox), 4)
        self.assertIn("Empréstimo renovado", mail.outbox[-1].subject)
        self.assertIn("4 de 4", mail.outbox[-1].body)
        # quinta vez: recusado
        self.liberar()
        r = self.renovar()
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.renovacoes, 4)
        r = self.client.get(reverse("emprestimos"))
        self.assertContains(r, "Renovações: 4 de 4")
        self.assertContains(r, "disabled")

    def test_novo_prazo_soma_7_dias_ao_prazo_atual(self):
        prazo_antigo = self.emp.data_prevista
        self.renovar()
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.data_prevista, calcular_prazo(prazo_antigo))
        dias = (timezone.localtime(self.emp.data_prevista).date() - timezone.localtime(prazo_antigo).date()).days
        self.assertGreaterEqual(dias, 7)                      # 7 ou mais (se pulou fim de semana/feriado)
        self.assertLess(timezone.localtime(self.emp.data_prevista).weekday(), 5)
        self.assertEqual(timezone.localtime(self.emp.data_prevista).time().hour, 23)  # vale até o fim do dia
        # logo em seguida não renova de novo: o novo prazo está longe
        self.renovar()
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.renovacoes, 1)

    def test_so_renova_perto_do_fim_do_prazo(self):
        mail.outbox.clear()
        hoje = timezone.localdate()
        # empréstimo novo (prazo daqui a 7 dias ou mais): bloqueado, com aviso da data
        self.emp.data_prevista = fim_do_dia(hoje + timedelta(days=7))
        self.emp.save()
        self.renovar()
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.renovacoes, 0)
        libera = (hoje + timedelta(days=6)).strftime("%d/%m")
        r = self.client.get(reverse("emprestimos"))
        self.assertContains(r, f"A renovação fica liberada a partir de {libera}")
        self.assertContains(r, "disabled")
        # véspera do prazo (dia do e-mail "devolução amanhã"): liberado
        self.emp.data_prevista = fim_do_dia(hoje + timedelta(days=1))
        self.emp.save()
        self.renovar()
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.renovacoes, 1)
        # o e-mail de renovação diz quando a próxima renovação será liberada
        self.assertIn("fica liberada a partir de", mail.outbox[-1].body)

    def test_so_no_ultimo_dia_quando_configurado_com_zero(self):
        with self.settings(RENOVACAO_LIBERA_DIAS_ANTES=0):
            self.emp.data_prevista = fim_do_dia(timezone.localdate() + timedelta(days=1))
            self.emp.save()
            self.assertIn("no último dia do prazo", self.emp.motivo_nao_renova())
            self.liberar()
            self.assertIsNone(self.emp.motivo_nao_renova())

    def test_prazo_exemplo_com_fim_de_semana(self):
        # prazo atual sexta 06/03/2026 → +7 = sexta 13/03/2026 (dia útil, fica)
        self.emp.data_prevista = fim_do_dia(date(2026, 3, 6))
        with mock.patch("django.utils.timezone.now", return_value=fim_do_dia(date(2026, 3, 5))):
            self.emp.renovar()
        self.assertEqual(timezone.localtime(self.emp.data_prevista).date(), date(2026, 3, 13))
        # prazo atual sexta 18/12/2026 → +7 = sexta 25/12 (Natal) → pula o fim de semana → segunda 28/12
        self.emp.data_prevista = fim_do_dia(date(2026, 12, 18))
        with mock.patch("django.utils.timezone.now", return_value=fim_do_dia(date(2026, 12, 17))):
            self.emp.renovar()
        self.assertEqual(timezone.localtime(self.emp.data_prevista).date(), date(2026, 12, 28))

    def test_renovar_zera_lembretes(self):
        self.emp.lembrete_enviado = self.emp.lembrete_dia_enviado = True
        self.emp.save()
        self.renovar()
        self.emp.refresh_from_db()
        self.assertFalse(self.emp.lembrete_enviado or self.emp.lembrete_dia_enviado)

    def test_atrasado_nao_renova(self):
        self.emp.data_prevista = fim_do_dia(timezone.localdate() - timedelta(days=1))
        self.emp.save()
        self.renovar()
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.renovacoes, 0)
        self.assertContains(self.client.get(reverse("emprestimos")), "não pode ser renovado")

    def test_ultimo_dia_ainda_nao_esta_atrasado(self):
        self.emp.data_prevista = fim_do_dia(timezone.localdate())
        self.emp.save()
        self.assertFalse(self.emp.atrasado)
        self.renovar()
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.renovacoes, 1)

    def test_nao_renova_de_outro_aluno_nem_devolvido_nem_por_get(self):
        outro = Usuario.objects.create_user("x@ceti.br", "Senha#12345", nome="X")
        emp_outro = Emprestimo.objects.create(livro=self.sem_tag, usuario=outro)
        self.assertEqual(self.renovar(emp_outro).status_code, 404)
        self.assertEqual(self.client.get(reverse("renovar", args=[self.emp.pk])).status_code, 405)
        self.emp.data_devolucao = timezone.now()
        self.emp.save()
        self.renovar()
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.renovacoes, 0)


class LembreteDoDiaTests(LembretesTests):
    def test_vespera_e_no_dia_sao_dois_lembretes(self):
        emp = self.novo_emprestimo(dias_para_prazo=0)
        emp.lembrete_enviado = True  # o da véspera já saiu ontem
        emp.save()
        self.rodar()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("devolução hoje", mail.outbox[0].subject)
        self.assertIn("renovar", mail.outbox[0].body)
        emp.refresh_from_db()
        self.assertTrue(emp.lembrete_dia_enviado)
        self.rodar()
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(emp.atrasado)  # no dia do prazo ainda não é atraso


class PainelEmprestimosTests(BaseTestCase):
    """Melhoria 3: o bibliotecário consulta empréstimos atuais, atrasados e finalizados no Painel."""
    def setUp(self):
        super().setUp()
        agora = timezone.now()
        self.outro = Usuario.objects.create_user("bia@ceti.br", "Senha#12345", nome="Bia Souza")
        # atrasado há 3 dias
        self.atrasado = Emprestimo.objects.create(
            livro=self.livro, usuario=self.aluno, data_emprestimo=agora - timedelta(days=10),
            data_prevista=fim_do_dia(timezone.localdate() - timedelta(days=3)))
        # vence hoje
        self.hoje = Emprestimo.objects.create(
            livro=self.sem_tag, usuario=self.outro, data_prevista=fim_do_dia(timezone.localdate()))
        # finalizado
        livro3 = Livro.objects.create(nome="Flask", autor="Miguel", categoria=self.cat)
        self.fim = Emprestimo.objects.create(livro=livro3, usuario=self.outro, data_devolucao=agora)
        self.url = reverse("painel_emprestimos")

    def test_aluno_nao_entra(self):
        self.entrar("aluno@ceti.br")
        self.assertRedirects(self.client.get(self.url), reverse("home"))

    def test_atuais_mostra_abertos_com_situacao(self):
        self.entrar("bib@ceti.br")
        r = self.client.get(self.url)
        self.assertEqual(list(r.context["pagina"]), [self.atrasado, self.hoje])  # quem vence antes no topo
        self.assertContains(r, "Atrasado há 3 dias")
        self.assertContains(r, "Vence hoje")
        self.assertNotContains(r, "Flask")
        self.assertEqual(r.context["contagem"], {"atuais": 2, "atrasados": 1, "hoje": 1})

    def test_filtros_por_situacao(self):
        self.entrar("bib@ceti.br")
        pega = lambda s: list(self.client.get(self.url, {"situacao": s}).context["pagina"])
        self.assertEqual(pega("atrasados"), [self.atrasado])
        self.assertEqual(pega("hoje"), [self.hoje])
        self.assertEqual(pega("finalizados"), [self.fim])
        self.assertEqual(len(pega("todos")), 3)
        self.assertEqual(len(pega("<script>")), 2)  # valor inválido volta para "atuais"

    def test_busca_por_aluno_email_e_livro(self):
        self.entrar("bib@ceti.br")
        pega = lambda q: list(self.client.get(self.url, {"situacao": "todos", "q": q}).context["pagina"])
        self.assertEqual(len(pega("bia")), 2)
        self.assertEqual(pega("bia@ceti")[0].usuario, self.outro)
        self.assertEqual(pega("Python 3"), [self.atrasado])
        self.assertEqual(pega("' OR 1=1 --"), [])

    def test_inicio_tem_link_para_os_atrasados(self):
        self.entrar("bib@ceti.br")
        self.assertContains(self.client.get(reverse("painel")), self.url + "?situacao=atrasados")


class PainelAlunosTests(BaseTestCase):
    """O bibliotecário cadastra o aluno no Painel; o aluno entra com e-mail e senha inicial."""
    def dados(self, **extra):
        d = {"nome": "Carla Lima", "email": "Carla@ceti.br", "serie": "3",
             "turma": "c", "senha": "abcd-2345-efgh"}
        d.update(extra)
        return d

    def test_aluno_nao_acessa_as_telas(self):
        self.entrar("aluno@ceti.br")
        for nome, args in [("painel_alunos", []), ("painel_aluno_novo", []), ("painel_aluno_editar", [self.aluno.pk])]:
            self.assertRedirects(self.client.get(reverse(nome, args=args)), reverse("home"), msg_prefix=nome)
        self.client.post(reverse("painel_aluno_novo"), self.dados())
        self.assertFalse(Usuario.objects.filter(email="carla@ceti.br").exists())

    def test_cadastrar_aluno_e_ele_entra_com_a_senha_inicial(self):
        mail.outbox.clear()
        self.entrar("bib@ceti.br")
        r = self.client.post(reverse("painel_aluno_novo"), self.dados(), follow=True)
        self.assertRedirects(r, reverse("painel_alunos"))
        self.assertContains(r, "Carla Lima")
        carla = Usuario.objects.get(email="carla@ceti.br")
        self.assertEqual((carla.serie, carla.is_active, carla.is_staff), ("3", True, False))
        # e-mail avisa da conta, mas NÃO leva a senha
        self.assertEqual(mail.outbox[0].to, ["carla@ceti.br"])
        self.assertIn("Sua conta foi criada", mail.outbox[0].subject)
        self.assertNotIn("abcd-2345-efgh", mail.outbox[0].body)
        # o aluno entra com as credenciais e já aparece no Balcão
        self.client.post(reverse("sair"))
        r = self.client.post(reverse("login"), {"email": "carla@ceti.br", "senha": "abcd-2345-efgh"})
        self.assertRedirects(r, reverse("home"))
        self.client.post(reverse("sair"))
        self.entrar("bib@ceti.br")
        self.assertContains(self.client.get(reverse("balcao")), "Carla Lima")

    def test_validacoes_do_cadastro(self):
        self.entrar("bib@ceti.br")
        r = self.client.post(reverse("painel_aluno_novo"), self.dados(email="ALUNO@ceti.br", senha="123"))
        self.assertContains(r, "Este e-mail já está cadastrado.")
        self.assertFalse(Usuario.objects.filter(nome="Carla Lima").exists())

    def test_editar_sem_senha_mantem_e_com_senha_troca(self):
        self.entrar("bib@ceti.br")
        url = reverse("painel_aluno_editar", args=[self.aluno.pk])
        base = {"nome": "Aluno Teste", "email": "aluno@ceti.br", "serie": "1",
                "turma": "a", "is_active": "on", "senha": ""}
        self.assertRedirects(self.client.post(url, base), reverse("painel_alunos"))
        self.aluno.refresh_from_db()
        self.assertTrue(self.aluno.check_password("Senha#12345"))   # senha mantida
        self.client.post(url, dict(base, senha="nova-2345-senha"))
        self.aluno.refresh_from_db()
        self.assertTrue(self.aluno.check_password("nova-2345-senha"))
        # desativar: some do Balcão, mas continua na lista de alunos
        self.client.post(url, {k: v for k, v in base.items() if k != "is_active"})
        self.aluno.refresh_from_db()
        self.assertFalse(self.aluno.is_active)
        self.client.get(reverse("painel"))  # consome o aviso "Dados de … atualizados"
        self.assertNotContains(self.client.get(reverse("balcao")), "Aluno Teste")
        self.assertContains(self.client.get(reverse("painel_alunos")), "desativado")

    def test_nao_edita_bibliotecario_pelo_painel(self):
        self.entrar("bib@ceti.br")
        self.assertEqual(self.client.get(reverse("painel_aluno_editar", args=[self.bib.pk])).status_code, 404)

    def test_busca_de_alunos(self):
        Usuario.objects.create_user("zeca@ceti.br", "Senha#12345", nome="Zeca", turma="Q")
        self.entrar("bib@ceti.br")
        pega = lambda q: [a.nome for a in self.client.get(reverse("painel_alunos"), {"q": q}).context["pagina"]]
        self.assertEqual(pega("zeca@"), ["Zeca"])
        self.assertEqual(pega("9999"), [])  # matrícula não existe mais
        self.assertNotIn("Bibliotecária", pega(""))


class AlterarSenhaTests(BaseTestCase):
    def test_aluno_troca_a_propria_senha(self):
        self.entrar("aluno@ceti.br")
        self.assertContains(self.client.get(reverse("home")), reverse("alterar_senha"))
        r = self.client.post(reverse("alterar_senha"), {"old_password": "errada", "new_password1": "Outra#56789",
                                                         "new_password2": "Outra#56789"})
        self.assertEqual(r.status_code, 200)  # senha atual errada: não troca
        r = self.client.post(reverse("alterar_senha"), {"old_password": "Senha#12345", "new_password1": "Outra#56789",
                                                         "new_password2": "Outra#56789"})
        self.assertRedirects(r, reverse("home"))
        self.aluno.refresh_from_db()
        self.assertTrue(self.aluno.check_password("Outra#56789"))
        self.assertEqual(self.client.get(reverse("emprestimos")).status_code, 200)  # continua logado

    def test_precisa_estar_logado(self):
        self.assertEqual(self.client.get(reverse("alterar_senha")).status_code, 302)

    def test_nome_curto_primeiro_nome_e_ultimo_sobrenome(self):
        casos = {
            "Alisson Michel da Silva Miranda": "Alisson Miranda",
            "Maria Clara Sousa": "Maria Sousa",
            "Ana Rocha": "Ana Rocha",
            "Pedro": "Pedro",
            "  João   Pedro  Alves  ": "João Alves",
            "João Pedro Silva Júnior": "João Silva Júnior",
            "Carlos Souza Filho": "Carlos Souza Filho",
        }
        for completo, curto in casos.items():
            self.assertEqual(Usuario(nome=completo).nome_curto, curto, completo)

    def test_topo_mostra_nome_curto_sem_cortar_a_tela(self):
        self.aluno.nome = "Alisson Michel da Silva Miranda"
        self.aluno.save()
        self.entrar("aluno@ceti.br")
        r = self.client.get(reverse("home"))
        self.assertContains(r, "Olá, <strong>Alisson Miranda</strong>")
        self.assertContains(r, "Seja bem-vindo(a), Alisson Miranda")
        self.assertNotContains(r, "Michel da Silva")

    def test_nome_de_quem_esta_logado_aparece_no_celular(self):
        self.entrar("aluno@ceti.br")
        r = self.client.get(reverse("home"))
        self.assertContains(r, 'class="usuario-celular d-sm-none')
        self.assertContains(r, "Olá, <strong>Aluno Teste</strong>")

    def test_aviso_por_email_quando_o_aluno_troca_a_senha(self):
        self.entrar("aluno@ceti.br")
        mail.outbox.clear()
        self.client.post(reverse("alterar_senha"), {"old_password": "errada", "new_password1": "Outra#56789",
                                                     "new_password2": "Outra#56789"})
        self.assertEqual(len(mail.outbox), 0)  # não trocou: nada de e-mail
        self.client.post(reverse("alterar_senha"), {"old_password": "Senha#12345", "new_password1": "Outra#56789",
                                                     "new_password2": "Outra#56789"})
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        self.assertEqual(m.to, ["aluno@ceti.br"])
        self.assertIn("Sua senha foi alterada", m.subject)
        self.assertIn("Se NÃO foi você, procure o bibliotecário", m.body)
        self.assertNotIn("Outra#56789", m.body)  # a senha nunca vai no e-mail

    def test_aviso_por_email_quando_o_bibliotecario_define_nova_senha(self):
        self.entrar("bib@ceti.br")
        url = reverse("painel_aluno_editar", args=[self.aluno.pk])
        base = {"nome": "Aluno Teste", "email": "aluno@ceti.br", "serie": "1",
                "turma": "a", "is_active": "on", "senha": ""}
        mail.outbox.clear()
        self.client.post(url, base)
        self.assertEqual(len(mail.outbox), 0)  # sem senha nova: sem aviso
        self.client.post(url, dict(base, senha="nova-2345-senha"))
        self.assertEqual(len(mail.outbox), 1)
        corpo = mail.outbox[0].body
        self.assertIn("O bibliotecário definiu uma nova senha", corpo)
        self.assertIn("Se você NÃO pediu essa troca, procure o bibliotecário", corpo)
        self.assertNotIn("nova-2345-senha", corpo)


class CodigoDeSegurancaVencidoTests(BaseTestCase):
    """Formulário enviado com o código de segurança (CSRF) vencido, ex.: aba antiga do celular."""

    def setUp(self):
        super().setUp()
        self.client = Client(enforce_csrf_checks=True)

    def test_login_com_codigo_vencido_volta_para_o_login_com_aviso(self):
        r = self.client.post(reverse("login"), {"email": "aluno@ceti.br", "senha": "Senha#12345"},
                             HTTP_REFERER="http://testserver" + reverse("login"))
        self.assertRedirects(r, reverse("login"), fetch_redirect_response=False)
        r = self.client.get(reverse("login"))
        self.assertContains(r, "o código de segurança venceu")
        self.assertNotIn("_auth_user_id", self.client.session)  # nada foi feito

    def test_sem_referer_vai_para_o_login(self):
        r = self.client.post(reverse("login"), {"email": "aluno@ceti.br"})
        self.assertRedirects(r, reverse("login"))

    def test_referer_de_outro_site_e_ignorado(self):
        r = self.client.post(reverse("login"), {}, HTTP_REFERER="https://site-malicioso.com/")
        self.assertRedirects(r, reverse("login"))

    def test_logado_volta_para_a_pagina_de_onde_veio(self):
        self.client.force_login(self.aluno)
        r = self.client.post(reverse("alterar_senha"), {}, HTTP_REFERER="http://testserver" + reverse("emprestimos"))
        self.assertRedirects(r, reverse("emprestimos"))

    def test_pedido_do_javascript_recebe_json(self):
        self.client.force_login(self.bib)
        r = self.client.post(reverse("api_balcao"), json.dumps({"acao": "devolucao", "uid_livro": "5687ebc2"}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 403)
        self.assertIn("desatualizada", r.json()["erro"])

    def test_pagina_de_login_nao_fica_guardada_no_navegador(self):
        self.assertIn("no-cache", Client().get(reverse("login"))["Cache-Control"])


class CadastroFechadoTests(BaseTestCase):
    """Padrão: só o bibliotecário cria contas de alunos."""

    def dados(self):
        return {"nome": "Intruso", "email": "intruso@ceti.br", "senha": "Segura#98765",
                "serie": "1", "turma": "A"}

    def test_login_nao_mostra_criar_conta(self):
        r = self.client.get(reverse("login"))
        self.assertNotContains(r, reverse("cadastro"))
        self.assertContains(r, "Procure o bibliotecário")

    def test_pagina_de_cadastro_volta_ao_login_com_aviso(self):
        r = self.client.get(reverse("cadastro"), follow=True)
        self.assertRedirects(r, reverse("login"))
        self.assertContains(r, "Procure o bibliotecário para realizar o seu cadastro.")

    def test_post_direto_nao_cria_conta_nem_envia_email(self):
        r = self.client.post(reverse("cadastro"), self.dados())
        self.assertRedirects(r, reverse("login"))
        self.assertFalse(Usuario.objects.filter(email="intruso@ceti.br").exists())
        self.assertEqual(len(mail.outbox), 0)

    def test_bibliotecario_continua_cadastrando_pelo_painel(self):
        self.entrar("bib@ceti.br")
        r = self.client.post(reverse("painel_aluno_novo"), self.dados())
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Usuario.objects.filter(email="intruso@ceti.br").exists())

    @override_settings(CADASTRO_PELO_ALUNO=True)
    def test_reabrir_o_cadastro_volta_o_botao(self):
        self.assertContains(self.client.get(reverse("login")), reverse("cadastro"))


class ManterConectadoTests(BaseTestCase):
    def test_sem_marcar_sai_ao_fechar_o_navegador(self):
        self.client.post(reverse("login"), {"email": "aluno@ceti.br", "senha": "Senha#12345"})
        self.assertTrue(self.client.session.get_expire_at_browser_close())

    def test_marcado_dura_7_dias(self):
        self.client.post(reverse("login"), {"email": "aluno@ceti.br", "senha": "Senha#12345", "manter_conectado": "on"})
        self.assertFalse(self.client.session.get_expire_at_browser_close())
        self.assertEqual(self.client.session.get_expiry_age(), 7 * 24 * 60 * 60)

    def test_tela_mostra_caixinha_e_aviso(self):
        r = self.client.get(reverse("login"))
        self.assertContains(r, 'name="manter_conectado"')
        self.assertContains(r, "Manter conectado por 7 dias")
        self.assertContains(r, "deixe desmarcado e clique em <strong>Sair</strong>")


class SenhaFacilTests(BaseTestCase):
    """As senhas do botão “Gerar senha fácil” (palavra + 4 números) passam nas regras de senha."""

    def test_todas_as_palavras_geram_senha_valida(self):
        import re
        from django.contrib.auth.password_validation import validate_password
        self.entrar("bib@ceti.br")
        html = self.client.get(reverse("painel_aluno_novo")).content.decode()
        lista = re.search(r"const PALAVRAS = \[(.*?)\];", html, re.S).group(1)
        palavras = re.findall(r'"([a-z]+)"', lista)
        self.assertGreaterEqual(len(palavras), 30)
        aluno = Usuario(nome="Carla Lima", email="carla@ceti.br")
        for palavra in palavras:
            for numeros in ("2345", "9876"):
                validate_password(palavra + numeros, user=aluno)  # erro = falha do teste

    def test_formulario_nao_pede_turma(self):
        self.entrar("bib@ceti.br")
        r = self.client.get(reverse("painel_aluno_novo"))
        self.assertNotIn("turma", r.context["form"].fields)
        self.assertNotContains(r, 'name="turma"')


class EnderecoAmigavelTests(BaseTestCase):
    def test_pagina_inicial_sem_login_vai_para_login_sem_next(self):
        r = self.client.get(reverse("home"))
        self.assertRedirects(r, reverse("login"))

    def test_outras_paginas_guardam_o_next(self):
        r = self.client.get(reverse("detalhe", args=[self.livro.pk]))
        self.assertRedirects(r, f"{reverse('login')}?next={reverse('detalhe', args=[self.livro.pk])}")


class FiltroSituacaoAcervoTests(BaseTestCase):
    """Filtro Todos / Disponíveis / Emprestados no acervo do aluno."""

    def setUp(self):
        super().setUp()
        self.outra = Categoria.objects.create(nome="Literatura")
        self.dom = Livro.objects.create(nome="Dom Casmurro", autor="Machado de Assis", categoria=self.outra, emprestado=True)
        Livro.objects.create(nome="Vidas Secas", autor="Graciliano Ramos", categoria=self.outra)
        self.livro.emprestado = True
        self.livro.save()
        self.entrar("aluno@ceti.br")

    def nomes(self, **q):
        return sorted(l.nome for l in self.client.get(reverse("home"), q).context["livros"])

    def test_disponiveis_e_emprestados(self):
        self.assertEqual(self.nomes(situacao="disponivel"), ["Django", "Vidas Secas"])
        self.assertEqual(self.nomes(situacao="emprestado"), ["Dom Casmurro", "Python 3"])
        self.assertEqual(len(self.nomes()), 4)
        self.assertEqual(len(self.nomes(situacao="qualquer-coisa")), 4)  # valor estranho = todos

    def test_filtro_junto_com_categoria_e_pesquisa(self):
        self.assertEqual(self.nomes(situacao="emprestado", categoria=self.outra.pk), ["Dom Casmurro"])
        self.assertEqual(self.nomes(situacao="disponivel", q="machado"), [])

    def test_botoes_mostram_quantidades_e_mantem_filtros(self):
        r = self.client.get(reverse("home"), {"categoria": self.outra.pk, "situacao": "emprestado"})
        opcoes = {o["rotulo"]: (o["qtd"], o["ativo"]) for o in r.context["opcoes_situacao"]}
        self.assertEqual(opcoes, {"Todos": (2, False), "Disponíveis": (1, False), "Emprestados": (1, True)})
        # o link "Disponíveis" mantém a categoria; a lista de categorias mantém a situação
        self.assertContains(r, f"?categoria={self.outra.pk}&amp;situacao=disponivel")
        self.assertContains(r, f"?categoria={self.cat.pk}&amp;situacao=emprestado")
        self.assertContains(r, 'name="situacao" value="emprestado"')  # a pesquisa também mantém

    def test_troca_suave_sem_recarregar(self):
        # o acervo.js troca só a parte dos livros; ele procura o bloco id="acervo"
        r = self.client.get(reverse("home"))
        self.assertContains(r, 'id="acervo"')
        self.assertContains(r, "livro/acervo.js")

    def test_categorias_em_menu_no_celular(self):
        r = self.client.get(reverse("home"), {"categoria": self.outra.pk})
        self.assertContains(r, 'id="categorias-celular"')
        self.assertContains(r, "Categoria: <strong>Literatura</strong>")
        self.assertContains(r, "categorias-fixas d-none d-md-block")


class BuscaAcervoTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.outra = Categoria.objects.create(nome="Literatura")
        Livro.objects.create(nome="Dom Casmurro", autor="Machado de Assis", categoria=self.outra)
        Livro.objects.create(nome="Vidas Secas", autor="Graciliano Ramos", co_autor="Fulano Revisor", categoria=self.outra)
        self.entrar("aluno@ceti.br")

    def nomes(self, r):
        return [l.nome for l in r.context["livros"]]

    def test_busca_pelo_titulo_sem_diferenciar_maiusculas(self):
        r = self.client.get(reverse("home"), {"q": "casmurro"})
        self.assertEqual(self.nomes(r), ["Dom Casmurro"])
        self.assertContains(r, "Resultados para")

    def test_busca_pelo_autor_e_coautor(self):
        self.assertEqual(self.nomes(self.client.get(reverse("home"), {"q": "machado"})), ["Dom Casmurro"])
        self.assertEqual(self.nomes(self.client.get(reverse("home"), {"q": "revisor"})), ["Vidas Secas"])

    def test_busca_respeita_a_categoria(self):
        r = self.client.get(reverse("home"), {"q": "python", "categoria": self.outra.pk})
        self.assertEqual(self.nomes(r), [])
        self.assertContains(r, "Nenhum livro encontrado")

    def test_busca_vazia_mostra_tudo_e_campo_aparece(self):
        r = self.client.get(reverse("home"), {"q": "   "})
        self.assertEqual(len(self.nomes(r)), 4)
        self.assertContains(r, 'name="q"')

    def test_busca_escapa_html(self):
        r = self.client.get(reverse("home"), {"q": "<script>x</script>"})
        self.assertNotContains(r, "<script>x</script>")


class LinkDoSiteNoEmailTests(BaseTestCase):
    @override_settings(SITE_URL="https://bibliotecaceti.vercel.app")
    def test_todo_email_tem_o_endereco_do_site(self):
        from . import emails
        mail.outbox.clear()
        emails.enviar_boas_vindas(self.aluno)
        self.assertIn("https://bibliotecaceti.vercel.app/", mail.outbox[0].body)


class BalcaoListasComPesquisaTests(BaseTestCase):
    def test_listas_do_balcao_tem_pesquisa(self):
        self.entrar("bib@ceti.br")
        r = self.client.get(reverse("balcao"))
        self.assertEqual(r.content.decode().count("data-pesquisavel="), 3)
        self.assertContains(r, "livro/select_busca.js")
        # a lista original continua na página (sem JavaScript, ela funciona sozinha)
        self.assertContains(r, 'id="aluno"')
        self.assertContains(r, "Aluno Teste")

    def test_emprestimo_sem_escolher_o_livro(self):
        # basta escolher o aluno e ler a etiqueta; a lista de livros fica escondida e aparece
        # no botão "Escolher na lista" (livro sem etiqueta ou quando precisar)
        self.entrar("bib@ceti.br")
        r = self.client.get(reverse("balcao"))
        self.assertContains(r, 'id="btn-rfid"')
        self.assertContains(r, 'id="btn-lista"')
        self.assertContains(r, '<div id="painel-lista" class="border rounded p-3 mt-3 d-none">')
        self.assertContains(r, 'id="btn-manual"')
        self.assertContains(r, "O sistema confere se é o mesmo livro")


class ConferirEtiquetaTests(BaseTestCase):
    def url(self, **q):
        return reverse("painel_conferir_etiqueta") + "?" + "&".join(f"{k}={v}" for k, v in q.items())

    def test_etiqueta_de_outro_livro_avisa_qual_e(self):
        self.entrar("bib@ceti.br")
        d = self.client.get(self.url(uid="5687EBC2")).json()
        self.assertEqual((d["livre"], d["livro"]), (False, "Python 3"))
        self.assertEqual(d["url"], reverse("painel_livro_editar", args=[self.livro.pk]))

    def test_etiqueta_livre_e_o_proprio_livro_na_edicao(self):
        self.entrar("bib@ceti.br")
        self.assertTrue(self.client.get(self.url(uid="04a1b2c3d4e5f6")).json()["livre"])
        self.assertTrue(self.client.get(self.url(uid="5687ebc2", livro=self.livro.pk)).json()["livre"])

    def test_etiqueta_invalida_e_aluno_sem_acesso(self):
        self.entrar("bib@ceti.br")
        self.assertEqual(self.client.get(self.url(uid="xyz")).status_code, 400)
        self.client.logout()
        self.entrar("aluno@ceti.br")
        self.assertRedirects(self.client.get(self.url(uid="5687ebc2")), reverse("home"))

    def test_salvar_com_etiqueta_repetida_continua_bloqueado(self):
        self.entrar("bib@ceti.br")
        r = self.client.post(reverse("painel_livro_novo"), {"nome": "Outro", "autor": "X", "categoria": self.cat.pk, "idtag": "5687ebc2"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Esta etiqueta já está cadastrada no livro")
        self.assertFalse(Livro.objects.filter(nome="Outro").exists())


class EmprestimoApagadoNoAdminTests(BaseTestCase):
    """Apagar ou editar o empréstimo pelo /admin/ deixa o livro com a situação certa."""
    def setUp(self):
        super().setUp()
        self.emp = Emprestimo.objects.create(livro=self.livro, usuario=self.aluno)
        self.livro.emprestado, self.livro.usuario = True, self.aluno
        self.livro.save()
        self.admin = Usuario.objects.create_superuser("root@ceti.br", "Senha#12345", nome="Admin")
        self.client.force_login(self.admin)

    def test_apagar_no_admin_libera_o_livro(self):
        url = reverse("admin:livro_emprestimo_delete", args=[self.emp.pk])
        self.client.post(url, {"post": "yes"})
        self.livro.refresh_from_db()
        self.assertEqual((self.livro.emprestado, self.livro.usuario), (False, None))

    def test_apagar_varios_de_uma_vez_libera_os_livros(self):
        self.client.post(reverse("admin:livro_emprestimo_changelist"),
                         {"action": "delete_selected", "_selected_action": [self.emp.pk], "post": "yes"})
        self.livro.refresh_from_db()
        self.assertFalse(self.livro.emprestado)

    def test_apagar_o_aluno_libera_o_livro(self):
        self.aluno.delete()
        self.livro.refresh_from_db()
        self.assertEqual((self.livro.emprestado, self.livro.usuario), (False, None))

    def test_apagar_emprestimo_antigo_nao_mexe_no_livro_emprestado(self):
        antigo = Emprestimo.objects.create(livro=self.livro, usuario=self.aluno,
                                           data_devolucao=timezone.now())
        antigo.delete()
        self.livro.refresh_from_db()
        self.assertEqual((self.livro.emprestado, self.livro.usuario), (True, self.aluno))

    def test_preencher_devolucao_no_admin_libera_o_livro(self):
        url = reverse("admin:livro_emprestimo_change", args=[self.emp.pk])
        agora = timezone.localtime()
        r = self.client.post(url, {
            "livro": self.livro.pk, "usuario": self.aluno.pk,
            "data_emprestimo_0": agora.strftime("%d/%m/%Y"), "data_emprestimo_1": "08:00:00",
            "data_prevista_0": "", "data_prevista_1": "",
            "data_devolucao_0": agora.strftime("%d/%m/%Y"), "data_devolucao_1": "09:00:00",
            "avaliacao": "", "renovacoes": "0"})
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["adminform"].form.errors)
        self.livro.refresh_from_db()
        self.assertFalse(self.livro.emprestado)


class ExemplaresTests(BaseTestCase):
    """Vários exemplares do mesmo livro aparecem juntos para o aluno, com "Disponível X de Y"."""
    def setUp(self):
        super().setUp()
        # 3 exemplares de "Sagarana" (mesmo ISBN; um com título digitado diferente) e 1 emprestado
        self.sag = [Livro.objects.create(nome=n, autor="Guimarães Rosa", categoria=self.cat,
                                         isbn="9788535908770", idtag=f"aa{i}")
                    for i, n in enumerate(["Sagarana", "Sagarana", "SAGARANA (exemplar 3)"])]
        self.sag[0].emprestado, self.sag[0].usuario = True, self.aluno
        self.sag[0].save()
        # sem ISBN: junta por título + autor, ignorando maiúsculas e espaços
        self.dom = [Livro.objects.create(nome=n, autor=a, categoria=self.cat)
                    for n, a in [("Dom Casmurro", "Machado de Assis"), ("dom  casmurro", "MACHADO DE ASSIS")]]
        for l in self.dom:
            l.emprestado, l.usuario = True, self.aluno
            l.save()

    def cartoes(self, **params):
        self.entrar("aluno@ceti.br")
        return self.client.get(reverse("home"), params)

    def test_um_cartao_por_titulo_com_disponivel_x_de_y(self):
        r = self.cartoes()
        nomes = [l.nome for l in r.context["livros"]]
        self.assertEqual(len([n for n in nomes if "agarana" in n.lower()]), 1)
        self.assertEqual(len([n for n in nomes if "casmurro" in n.lower()]), 1)
        self.assertContains(r, "Disponível: 2 de 3")
        self.assertContains(r, "Emprestado (0 de 2)")
        # Python 3, Django, Sagarana e Dom Casmurro
        self.assertEqual(r.context["total_acervo"], 4)
        self.assertEqual(r.context["categorias"][0].qtd, 4)

    def test_filtros_contam_titulos(self):
        r = self.cartoes()
        qtd = {o["rotulo"]: o["qtd"] for o in r.context["opcoes_situacao"]}
        self.assertEqual(qtd, {"Todos": 4, "Disponíveis": 3, "Emprestados": 1})
        disp = [l.nome for l in self.cartoes(situacao="disponivel").context["livros"]]
        self.assertTrue(any("agarana" in n.lower() for n in disp))  # 2 de 3 livres
        emp = [l.nome for l in self.cartoes(situacao="emprestado").context["livros"]]
        self.assertEqual(emp, ["Dom Casmurro"])

    def test_cartao_leva_a_um_exemplar_disponivel(self):
        sag = next(l for l in self.cartoes().context["livros"] if "agarana" in l.nome.lower())
        self.assertFalse(sag.emprestado)

    def test_detalhe_mostra_exemplares_e_historico_de_todos(self):
        Emprestimo.objects.create(livro=self.sag[0], usuario=self.aluno)
        Emprestimo.objects.create(livro=self.sag[1], usuario=self.aluno, data_devolucao=timezone.now())
        self.entrar("aluno@ceti.br")
        r = self.client.get(reverse("detalhe", args=[self.sag[2].pk]))
        self.assertContains(r, "3 na biblioteca")
        self.assertContains(r, "Disponível: 2 de 3")
        self.assertEqual(len(r.context["historico"]), 2)
        self.assertNotContains(r, "aa0")  # aluno não vê as etiquetas
        self.client.logout()
        self.entrar("bib@ceti.br")
        self.assertContains(self.client.get(reverse("detalhe", args=[self.sag[2].pk])), "aa0")

    def test_livro_unico_continua_como_antes(self):
        self.entrar("aluno@ceti.br")
        r = self.client.get(reverse("detalhe", args=[self.livro.pk]))
        self.assertNotContains(r, "na biblioteca")
        self.assertNotContains(r, " de 1")

    def test_mais_um_exemplar_copia_os_dados_e_a_capa(self):
        self.sag[1].img = "capa_livro/sagarana.jpg"
        self.sag[1].save()
        self.entrar("bib@ceti.br")
        url = reverse("painel_livro_novo") + f"?copiar={self.sag[1].pk}"
        r = self.client.get(url)
        self.assertContains(r, "Adicionar exemplar de")
        form = r.context["form"]
        self.assertEqual(form.initial["nome"], "Sagarana")
        self.assertEqual(form.initial["isbn"], "9788535908770")
        self.assertNotIn("idtag", form.initial)
        dados = {k: v for k, v in form.initial.items() if v is not None}
        dados.update(categoria=self.cat.pk, idtag="bb99", data_publicacao="2020-01-01", salvar_e_novo="1")
        r = self.client.post(url, dados)
        self.assertRedirects(r, url, fetch_redirect_response=False)
        novo = Livro.objects.get(idtag="bb99")
        self.assertEqual((novo.nome, novo.isbn, novo.img.name), ("Sagarana", "9788535908770", "capa_livro/sagarana.jpg"))
        self.assertFalse(novo.emprestado)

    def test_exemplares_em_sequencia_ate_terminar(self):
        self.entrar("bib@ceti.br")
        url = reverse("painel_livro_novo") + f"?copiar={self.livro.pk}"
        r = self.client.get(url)
        self.assertContains(r, "Salvar e ler o próximo exemplar")
        base = {"nome": "Python 3", "autor": "Eric Matthes", "categoria": self.cat.pk, "edicao": 1,
                "idioma": "PT-BR", "data_publicacao": "2020-01-01"}
        r = self.client.post(url, dict(base, idtag="cc01", salvar_e_novo="1"), follow=True)
        self.assertEqual(r.redirect_chain[-1][0], url)
        self.assertContains(r, "Agora são 2 exemplares")
        self.assertContains(r, "cadastrados até agora: 2")
        r = self.client.post(url, dict(base, idtag="cc02"), follow=True)
        self.assertEqual(r.redirect_chain[-1][0], reverse("painel_livros"))
        self.assertContains(r, "Agora são 3 exemplares")

    def test_contagem_de_titulos_e_exemplares(self):
        self.entrar("aluno@ceti.br")
        self.assertContains(self.client.get(reverse("home")), "4 livro(s) (7 exemplares)")
        self.client.logout()
        self.entrar("bib@ceti.br")
        r = self.client.get(reverse("painel"))
        self.assertEqual(r.context["total_livros"], 7)  # o Painel conta cada exemplar como um livro
        self.assertContains(r, "7 livro(s) cadastrado(s).")

    def test_lista_do_painel_tem_botao_de_exemplar(self):
        self.entrar("bib@ceti.br")
        self.assertContains(self.client.get(reverse("painel_livros")),
                            reverse("painel_livro_novo") + f"?copiar={self.livro.pk}")

"""Testes da busca por ISBN. As APIs são SIMULADAS (mock): os testes não usam a internet."""
import io
from unittest import mock

from django.core.cache import cache
from django.urls import reverse

from . import isbn as isbn_api
from .models import Livro
from .tests import BaseTestCase

BRASILAPI_1984 = {
    "isbn": "9788535914849", "title": "1984", "subtitle": None,
    "authors": ["George Orwell", "Alexandre Hubner", "Heloisa Jahn"],
    "publisher": "Companhia das Letras", "synopsis": "Distopia clássica.\n", "year": 2009,
    "page_count": 416, "subjects": ["Literatura", "Literatura"], "cover_url": None,
}


def falsa_api(respostas):
    """Simula as APIs: devolve a resposta conforme o pedaço do endereço."""
    def _json(url):
        for trecho, resposta in respostas.items():
            if trecho in url:
                return resposta
        return None
    return _json


class ValidacaoIsbnTests(BaseTestCase):
    def test_isbn13_com_e_sem_tracos(self):
        self.assertEqual(isbn_api.para_13("978-85-359-1484-9"), "9788535914849")
        self.assertEqual(isbn_api.para_13(" 9788535914849 "), "9788535914849")

    def test_isbn10_vira_13(self):
        self.assertEqual(isbn_api.para_13("8535914846"), "9788535914849")
        self.assertEqual(isbn_api.para_13("0-306-40615-2"), "9780306406157")

    def test_digito_verificador_errado_e_recusado(self):
        for errado in ("9788535914840", "8535914840", "123", "abc", "", None, "9998535914849"):
            self.assertIsNone(isbn_api.para_13(errado), errado)


class BuscaIsbnTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.entrar("bib@ceti.br")

    def buscar(self, isbn):
        return self.client.get(reverse("painel_buscar_isbn"), {"isbn": isbn})

    def test_encontra_na_brasilapi_e_completa_com_open_library(self):
        from .models import Categoria
        lit = Categoria.objects.create(nome="Literatura")
        ol = {"ISBN:9788535914849": {"title": "1984", "authors": [{"name": "George Orwell"}],
                                     "publishers": [{"name": "Cia"}], "publish_date": "2009", "number_of_pages": 414}}
        with mock.patch.object(isbn_api, "_json", side_effect=falsa_api({"brasilapi": BRASILAPI_1984, "openlibrary": ol})) as m:
            r = self.buscar("978-85-359-1484-9")
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertTrue(d["ok"])
        l = d["livro"]
        self.assertEqual((l["nome"], l["autor"], l["editora"], l["ano"], l["paginas"]),
                         ("1984", "George Orwell", "Companhia das Letras", 2009, 416))
        self.assertEqual(l["co_autor"], "Alexandre Hubner, Heloisa Jahn")
        self.assertEqual(l["idioma"], "PT-BR")          # prefixo 978-85 = Brasil
        self.assertEqual(l["fontes"], ["BrasilAPI"])     # já tinha o essencial: não consultou as outras
        self.assertEqual(m.call_count, 1)
        self.assertEqual(d["categoria_id"], lit.pk)     # assunto "Literatura" = categoria existente
        self.assertIn("covers.openlibrary.org/b/isbn/9788535914849", l["capas"][0])

    def test_brasilapi_sem_livro_usa_open_library(self):
        ol = {"ISBN:9780306406157": {"title": "Livro X", "authors": [{"name": "Autora Y"}],
                                     "publishers": [{"name": "Ed Z"}], "publish_date": "May 1990", "number_of_pages": 100}}
        with mock.patch.object(isbn_api, "_json", side_effect=falsa_api({"openlibrary": ol})):
            l = self.buscar("0306406152").json()["livro"]
        self.assertEqual((l["nome"], l["autor"], l["ano"]), ("Livro X", "Autora Y", 1990))
        self.assertIn("Open Library", l["fontes"])
        self.assertNotIn("idioma", l)  # não é ISBN brasileiro e a API não disse o idioma

    def test_nao_encontrado_e_isbn_invalido(self):
        with mock.patch.object(isbn_api, "_json", return_value=None):
            r = self.buscar("9788535914849")
        self.assertEqual(r.status_code, 404)
        self.assertIn("não encontrado", r.json()["erro"])
        self.assertEqual(self.buscar("12345").status_code, 400)
        self.assertEqual(self.buscar("' OR 1=1 --").status_code, 400)

    def test_resultado_fica_em_cache(self):
        with mock.patch.object(isbn_api, "_json", side_effect=falsa_api({"brasilapi": BRASILAPI_1984})) as m:
            self.buscar("9788535914849")
            self.buscar("9788535914849")
        self.assertEqual(m.call_count, 1)

    def test_avisa_exemplar_repetido(self):
        Livro.objects.create(nome="1984 (exemplar 1)", autor="Orwell", categoria=self.cat, isbn="9788535914849")
        with mock.patch.object(isbn_api, "_json", side_effect=falsa_api({"brasilapi": BRASILAPI_1984})):
            d = self.buscar("9788535914849").json()
        self.assertEqual(d["ja_cadastrados"], ["1984 (exemplar 1)"])

    def test_aluno_e_visitante_nao_usam_a_busca(self):
        self.client.logout()
        self.assertEqual(self.buscar("9788535914849").status_code, 302)
        self.entrar("aluno@ceti.br")
        self.assertRedirects(self.buscar("9788535914849"), reverse("home"))


class CadastroComIsbnTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.entrar("bib@ceti.br")

    def dados(self, **extra):
        d = {"nome": "1984", "autor": "George Orwell", "categoria": self.cat.pk, "data_publicacao": "2009-01-01",
             "edicao": "1", "idioma": "PT-BR", "idtag": "", "isbn": "978-85-359-1484-9"}
        d.update(extra)
        return d

    def test_salva_isbn_normalizado_e_recusa_invalido(self):
        self.client.post(reverse("painel_livro_novo"), self.dados())
        self.assertEqual(Livro.objects.get(nome="1984").isbn, "9788535914849")
        r = self.client.post(reverse("painel_livro_novo"), self.dados(nome="Outro", isbn="9788535914840"))
        self.assertContains(r, "ISBN inválido")

    def test_baixa_a_capa_quando_marcado(self):
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (20, 30), "green").save(buf, "JPEG")
        with mock.patch.object(isbn_api, "_baixar", return_value=(buf.getvalue(), "image/jpeg")):
            self.client.post(reverse("painel_livro_novo"), self.dados(usar_capa_isbn="on"))
        livro = Livro.objects.get(nome="1984")
        self.assertTrue(livro.img.name.startswith("capa_livro/isbn_9788535914849"))
        livro.img.delete(save=False)  # não deixa arquivo de teste na pasta media

    def test_capa_que_nao_e_imagem_e_recusada(self):
        with mock.patch.object(isbn_api, "_baixar", return_value=(b"<html>", "text/html")):
            r = self.client.post(reverse("painel_livro_novo"), self.dados(usar_capa_isbn="on"), follow=True)
        self.assertFalse(Livro.objects.get(nome="1984").img)
        self.assertContains(r, "Não foi possível baixar a capa")

    def test_busca_do_painel_acha_por_isbn(self):
        Livro.objects.create(nome="1984", autor="Orwell", categoria=self.cat, isbn="9788535914849")
        r = self.client.get(reverse("painel_livros"), {"q": "978-85-359-1484-9"})
        self.assertContains(r, "1984")


GOOGLE_COM_CAPA = {"items": [{"id": "AbC123xyz_", "volumeInfo": {
    "title": "Entrarei no altar de Deus", "authors": ["Michel Pagiossi Silva"], "publisher": "Cultor de Livros",
    "publishedDate": "2020-05-01", "pageCount": 180, "description": "Um guia sobre a liturgia.",
    "language": "pt", "imageLinks": {"thumbnail": "http://books.google.com/x"}}}]}


class GoogleBooksTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()

    def test_usa_a_chave_quando_configurada_e_nao_quando_ausente(self):
        urls = []
        with mock.patch.object(isbn_api, "_json", side_effect=lambda u: urls.append(u)):
            with self.settings(GOOGLE_BOOKS_API_KEY="CHAVE-TESTE"):
                isbn_api._google("9786599009143")
            # Sem chave: força vazio (no computador do bibliotecário a variável de ambiente existe).
            with self.settings(GOOGLE_BOOKS_API_KEY=""):
                isbn_api._google("9786599009143")
        self.assertIn("key=CHAVE-TESTE", urls[0])
        self.assertNotIn("key=", urls[1])

    def test_google_completa_descricao_ano_paginas_e_capa(self):
        brasil = {"title": "Entrarei no altar de Deus", "authors": ["Michel Pagiossi Silva"],
                  "publisher": "Cultor de Livros", "synopsis": None, "year": None, "page_count": None}
        with self.settings(GOOGLE_BOOKS_API_KEY="CHAVE-TESTE"), \
                mock.patch.object(isbn_api, "_json", side_effect=falsa_api({"brasilapi": brasil, "googleapis": GOOGLE_COM_CAPA})):
            d = isbn_api.buscar("9786599009143")
        self.assertEqual(d["descricao"], "Um guia sobre a liturgia.")
        self.assertEqual((d["ano"], d["paginas"]), (2020, 180))
        self.assertEqual(d["fontes"], ["BrasilAPI", "Google Books"])
        self.assertEqual(d["capas"][1], "https://books.google.com/books/content?id=AbC123xyz_&printsec=frontcover&img=1&zoom=1")
        self.assertNotIn("google_id", d)

    def test_capa_do_google_quando_open_library_nao_tem(self):
        import urllib.error
        respostas = iter([urllib.error.HTTPError("u", 404, "nf", {}, None), (b"\xff\xd8jpeg", "image/jpeg")])

        def baixar(url, limite=0):
            r = next(respostas)
            if isinstance(r, Exception):
                raise r
            return r
        with mock.patch.object(isbn_api, "_json", side_effect=falsa_api({"googleapis": GOOGLE_COM_CAPA})), \
                mock.patch.object(isbn_api, "_baixar", side_effect=baixar):
            self.assertEqual(isbn_api.baixar_capa("9786599009143"), b"\xff\xd8jpeg")

    def test_chave_nao_aparece_no_log(self):
        import urllib.error
        erro = urllib.error.HTTPError("u", 429, "Too Many", {}, None)
        with self.settings(GOOGLE_BOOKS_API_KEY="SEGREDO123"), \
                mock.patch.object(isbn_api, "_baixar", side_effect=erro), \
                self.assertLogs("livro.isbn", level="WARNING") as logs:
            isbn_api._google("9786599009143")
        self.assertNotIn("SEGREDO123", "\n".join(logs.output))
        self.assertIn("key=***", "\n".join(logs.output))

    def test_id_do_google_invalido_nao_vira_endereco(self):
        self.assertIsNone(isbn_api.capa_google("../../etc"))
        self.assertIsNone(isbn_api.capa_google(None))


class CategoriaPeloIsbnTests(BaseTestCase):
    """A busca só marca uma categoria que já existe com o nome de um assunto; não deduz nem cria."""
    def setUp(self):
        super().setUp()
        cache.clear()
        self.entrar("bib@ceti.br")

    def busca(self, assuntos):
        api = {"title": "Livro", "authors": ["A"], "publisher": "E", "year": 2020, "page_count": 10,
               "subjects": assuntos}
        with mock.patch.object(isbn_api, "_json", side_effect=falsa_api({"brasilapi": api})):
            return self.client.get(reverse("painel_buscar_isbn"), {"isbn": "9788535914849"}).json()

    def test_usa_categoria_existente_com_o_mesmo_nome(self):
        from .models import Categoria
        lit = Categoria.objects.create(nome="Literatura")
        self.assertEqual(self.busca(["literatura"])["categoria_id"], lit.pk)

    def test_sem_categoria_igual_fica_vazia_e_nada_e_criado(self):
        from .models import Categoria
        antes = Categoria.objects.count()
        d = self.busca(["Liturgia"])
        self.assertIsNone(d["categoria_id"])
        self.assertNotIn("categoria_nova", d)
        self.assertEqual(Categoria.objects.count(), antes)

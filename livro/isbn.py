"""Busca dos dados de um livro pelo ISBN em APIs gratuitas.

Ordem: 1) BrasilAPI (base da CBL, melhor para livros brasileiros)
       2) Open Library (mundial; traz idioma e capa)
       3) Google Books (sem chave a cota é pequena: fica por último)
O que uma API não trouxer, a próxima completa.
"""
import json
import logging
import re
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.core.cache import cache

log = logging.getLogger(__name__)

TIMEOUT = 6                       # segundos por API
TAMANHO_MAX_CAPA = 5 * 1024 * 1024  # 5 MB
CABECALHOS = {"User-Agent": "SGE-Biblioteca/1.0 (sistema escolar)"}
CAMPOS_PRINCIPAIS = ("nome", "editora", "ano", "paginas")  # + autores


# ---------------------------------------------------------------------------
# Validação do ISBN
# ---------------------------------------------------------------------------

def normalizar(texto):
    """Tira traços, espaços e pontos: '978-85-359-1484-9' -> '9788535914849'."""
    return re.sub(r"[^0-9Xx]", "", str(texto or "")).upper()


def _valido_10(isbn):
    if not re.fullmatch(r"\d{9}[\dX]", isbn):
        return False
    soma = sum((10 - i) * (10 if c == "X" else int(c)) for i, c in enumerate(isbn))
    return soma % 11 == 0


def _valido_13(isbn):
    if not re.fullmatch(r"97[89]\d{10}", isbn):
        return False
    soma = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(isbn))
    return soma % 10 == 0


def para_13(texto):
    """Devolve o ISBN-13 válido (converte ISBN-10) ou None se o número estiver errado.
    O último dígito é um dígito verificador: um erro de digitação quase sempre é detectado."""
    isbn = normalizar(texto)
    if len(isbn) == 13 and _valido_13(isbn):
        return isbn
    if len(isbn) == 10 and _valido_10(isbn):
        base = "978" + isbn[:9]
        dv = (10 - sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(base)) % 10) % 10
        return base + str(dv)
    return None


def capa_open_library(isbn13):
    """Endereço da capa na Open Library (montado só a partir dos dígitos do ISBN)."""
    return f"https://covers.openlibrary.org/b/isbn/{isbn13}-L.jpg?default=false"


def capa_google(volume_id):
    """Endereço da capa no Google Books, montado só a partir do id do volume (validado)."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,20}", volume_id or ""):
        return None
    return f"https://books.google.com/books/content?id={volume_id}&printsec=frontcover&img=1&zoom=1"


def _chave_google():
    return getattr(settings, "GOOGLE_BOOKS_API_KEY", "")


def _sem_chave(url):
    """Esconde a chave do Google antes de escrever o endereço no log."""
    return re.sub(r"key=[^&]+", "key=***", url)


# ---------------------------------------------------------------------------
# Acesso às APIs
# ---------------------------------------------------------------------------

def _baixar(url, limite=1024 * 1024):
    req = urllib.request.Request(url, headers=CABECALHOS)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read(limite + 1), r.headers.get("Content-Type", "")


def _json(url):
    try:
        corpo, _ = _baixar(url)
        return json.loads(corpo)
    except urllib.error.HTTPError as e:
        if e.code not in (400, 404):  # 400/404 = livro não encontrado (normal)
            log.warning("API de ISBN respondeu %s: %s", e.code, _sem_chave(url))
    except Exception as e:  # sem internet, tempo esgotado, JSON quebrado...
        log.warning("Falha ao consultar %s: %s", _sem_chave(url), _sem_chave(str(e)))
    return None


def _brasilapi(isbn):
    d = _json(f"https://brasilapi.com.br/api/isbn/v1/{isbn}")
    if not d or not d.get("title"):
        return {}
    autores = [a for a in (d.get("authors") or []) if a]
    return {
        "nome": d.get("title"),
        "subtitulo": d.get("subtitle"),
        "autores": autores,
        "editora": d.get("publisher"),
        "ano": d.get("year"),
        "paginas": d.get("page_count"),
        "descricao": (d.get("synopsis") or "").strip(),
        "assuntos": list(dict.fromkeys(d.get("subjects") or [])),
        "capa_url": d.get("cover_url"),
    }


def _open_library(isbn):
    d = _json(f"https://openlibrary.org/api/books?bibkeys=ISBN:{isbn}&format=json&jscmd=data")
    livro = (d or {}).get(f"ISBN:{isbn}")
    if not livro:
        return {}
    ano = re.search(r"\d{4}", livro.get("publish_date") or "")
    return {
        "nome": livro.get("title"),
        "subtitulo": livro.get("subtitle"),
        "autores": [a.get("name") for a in livro.get("authors") or [] if a.get("name")],
        "editora": ((livro.get("publishers") or [{}])[0]).get("name"),
        "ano": int(ano.group()) if ano else None,
        "paginas": livro.get("number_of_pages"),
        "assuntos": [s.get("name") for s in (livro.get("subjects") or [])[:5] if s.get("name")],
        "capa_url": (livro.get("cover") or {}).get("large"),
    }


def _google(isbn):
    # Sem chave, a cota é dividida com o mundo todo e costuma dar "429 Too Many Requests".
    # Com a chave gratuita (GOOGLE_BOOKS_API_KEY), são cerca de 1.000 consultas por dia.
    params = {"q": f"isbn:{isbn}", "country": "BR"}
    if _chave_google():
        params["key"] = _chave_google()
    d = _json("https://www.googleapis.com/books/v1/volumes?" + urllib.parse.urlencode(params))
    itens = (d or {}).get("items") or []
    if not itens:
        return {}
    v = itens[0].get("volumeInfo", {})
    # Só guarda o id se o Google tiver capa (imageLinks); senão ele devolve uma imagem genérica.
    google_id = itens[0].get("id") if v.get("imageLinks") else None
    ano = re.search(r"\d{4}", v.get("publishedDate") or "")
    idioma = {"pt": "PT-BR", "pt-BR": "PT-BR", "en": "EN", "es": "ES"}.get(v.get("language"))
    return {
        "nome": v.get("title"),
        "subtitulo": v.get("subtitle"),
        "autores": v.get("authors") or [],
        "editora": v.get("publisher"),
        "ano": int(ano.group()) if ano else None,
        "paginas": v.get("pageCount"),
        "descricao": v.get("description"),
        "idioma": idioma,
        "assuntos": v.get("categories") or [],
        "google_id": google_id,
    }


FONTES = [("BrasilAPI", _brasilapi), ("Open Library", _open_library), ("Google Books", _google)]


def buscar(isbn13):
    """Junta os dados das APIs. Devolve um dicionário (vazio se nenhuma achou o livro)."""
    chave = f"isbn:{isbn13}"
    guardado = cache.get(chave)
    if guardado is not None:
        return guardado

    dados, fontes = {}, []
    for nome, consultar in FONTES:
        achado = consultar(isbn13)
        if not achado:
            continue
        fontes.append(nome)
        for campo, valor in achado.items():
            if valor and not dados.get(campo):
                dados[campo] = valor
        # Com a chave do Google, vale continuar até achar também a descrição.
        essenciais = CAMPOS_PRINCIPAIS + (("descricao",) if _chave_google() else ())
        if all(dados.get(c) for c in essenciais) and dados.get("autores"):
            break  # já tem o essencial: não precisa perguntar às outras

    if dados:
        autores = dados.pop("autores", [])
        dados["autor"] = autores[0] if autores else ""
        dados["co_autor"] = ", ".join(autores[1:])
        if not dados.get("idioma") and isbn13[3:5] in ("85", "65"):
            dados["idioma"] = "PT-BR"  # 978-85 e 978-65 são os prefixos do Brasil
        dados["isbn"] = isbn13
        dados["fontes"] = fontes
        # Capas possíveis, em ordem. Os endereços são montados pelo servidor só com o ISBN
        # ou com o id do Google (o servidor nunca baixa um endereço qualquer vindo de fora).
        dados.pop("capa_url", None)
        dados["capas"] = [u for u in (capa_open_library(isbn13), capa_google(dados.pop("google_id", None))) if u]
        cache.set(chave, dados, 60 * 60 * 24)  # guarda 1 dia: não repete a consulta
    return dados


def baixar_capa(isbn13):
    """Baixa a primeira capa disponível (Open Library, depois Google Books).
    Só aceita JPEG/PNG de até 5 MB. Devolve os bytes ou None."""
    dados = buscar(isbn13)  # normalmente já está no cache
    for url in dados.get("capas") or [capa_open_library(isbn13)]:
        try:
            corpo, tipo = _baixar(url, limite=TAMANHO_MAX_CAPA)
        except Exception as e:
            log.warning("Capa não baixada para %s: %s", isbn13, e)
            continue
        if len(corpo) <= TAMANHO_MAX_CAPA and tipo.split(";")[0] in ("image/jpeg", "image/png"):
            return corpo
    return None

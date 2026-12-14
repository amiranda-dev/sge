"""Vários exemplares do mesmo livro.

Cada exemplar continua cadastrado como um Livro (com a própria etiqueta). Para o aluno,
as cópias iguais aparecem juntas num cartão só, com "Disponível X de Y".

Dois cadastros são considerados o mesmo livro quando têm o mesmo ISBN OU o mesmo
título e autor (sem ligar para maiúsculas e espaços extras).
"""
from django.db.models import Q


def _texto(valor):
    return " ".join((valor or "").lower().split())


def _chaves(livro):
    chaves = [("titulo", _texto(livro.nome), _texto(livro.autor))]
    if livro.isbn:
        chaves.append(("isbn", livro.isbn))
    return chaves


def agrupar(livros):
    """Junta os exemplares iguais e devolve um livro por título, na ordem recebida.

    O livro devolvido representa o grupo (de preferência um exemplar disponível e com capa)
    e ganha: total_exemplares, exemplares_livres e exemplares (a lista de cópias)."""
    livros = list(livros)
    pai = list(range(len(livros)))

    def raiz(i):
        while pai[i] != i:
            pai[i] = pai[pai[i]]
            i = pai[i]
        return i

    primeiro_com = {}
    for i, livro in enumerate(livros):
        for chave in _chaves(livro):
            if chave in primeiro_com:
                pai[raiz(i)] = raiz(primeiro_com[chave])
            else:
                primeiro_com[chave] = i

    grupos = {}
    for i, livro in enumerate(livros):
        grupos.setdefault(raiz(i), []).append(livro)

    obras = []
    for copias in grupos.values():
        rep = min(copias, key=lambda l: (l.emprestado, not l.img, l.pk))
        rep.exemplares = copias
        rep.total_exemplares = len(copias)
        rep.exemplares_livres = sum(1 for l in copias if not l.emprestado)
        obras.append(rep)
    return obras


def exemplares_de(livro):
    """Todos os exemplares do mesmo livro (incluindo ele mesmo), por ordem de cadastro."""
    from .models import Livro

    filtro = Q(nome__iexact=livro.nome.strip(), autor__iexact=livro.autor.strip())
    if livro.isbn:
        filtro |= Q(isbn=livro.isbn)
    candidatos = Livro.objects.filter(filtro | Q(pk=livro.pk)).order_by("pk")
    for obra in agrupar(candidatos):
        if any(l.pk == livro.pk for l in obra.exemplares):
            return sorted(obra.exemplares, key=lambda l: l.pk)
    return [livro]

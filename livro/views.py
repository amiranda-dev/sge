import json
import re
from collections import Counter
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from usuarios.models import Usuario

from . import emails, exemplares
from .models import Categoria, Emprestimo, Livro

UID_RE = re.compile(r"^[0-9a-f]{4,20}$")
PERM_BALCAO = "livro.add_emprestimo"


def _uid(valor):
    """Normaliza o UID lido pelo ESP32 (hex minúsculo, sem espaços/dois-pontos)."""
    uid = re.sub(r"[\s:\-]", "", str(valor or "")).lower()
    return uid if UID_RE.match(uid) else None


def _alunos(so_ativos=True):
    """Contas de aluno: sem acesso de administrador e fora do grupo Bibliotecário
    (por padrão, só as ativas)."""
    contas = Usuario.objects.filter(is_staff=False, is_superuser=False).exclude(groups__name="Bibliotecário")
    return contas.filter(is_active=True) if so_ativos else contas


def _id(valor):
    """Converte um id vindo do navegador em número inteiro positivo, ou None se for inválido.
    Segurança: nunca passa texto, lista ou objeto para a consulta (evita erro 500 com payloads
    como "' OR 1=1 --" e garante que só números chegam ao banco)."""
    if isinstance(valor, bool):
        return None
    if isinstance(valor, int):
        numero = valor
    elif isinstance(valor, str) and valor.strip().isdigit() and len(valor.strip()) <= 18:
        numero = int(valor.strip())
    else:
        return None
    return numero if 0 < numero < 2**63 else None


# --------------------------------------------------------------------------
# Telas do aluno
# --------------------------------------------------------------------------

SITUACOES_ACERVO = {"disponivel": "Disponíveis", "emprestado": "Emprestados"}


def home(request):
    # Sem login, vai direto para /login/ (sem o "?next=/": depois de entrar,
    # cada perfil já cai na página certa).
    if not request.user.is_authenticated:
        return redirect("login")
    livros = Livro.objects.select_related("categoria")
    # Exemplares iguais contam como um título só (ver livro/exemplares.py).
    titulos_do_acervo = exemplares.agrupar(
        Livro.objects.only("pk", "nome", "autor", "isbn", "img", "emprestado", "categoria_id"))
    qtd_por_categoria = Counter(t.categoria_id for t in titulos_do_acervo)
    categorias = list(Categoria.objects.filter(pk__in=qtd_por_categoria))
    for c in categorias:
        c.qtd = qtd_por_categoria[c.pk]
    atual = None
    cat_id = request.GET.get("categoria", "")
    if cat_id.isdigit():
        atual = Categoria.objects.filter(pk=cat_id).first()
        if atual:
            livros = livros.filter(categoria=atual)
    busca = request.GET.get("q", "").strip()[:100]
    if busca:
        livros = livros.filter(Q(nome__icontains=busca) | Q(autor__icontains=busca) | Q(co_autor__icontains=busca))

    # Filtro de situação (Todos / Disponíveis / Emprestados), junto com a categoria e a pesquisa.
    situacao = request.GET.get("situacao", "")
    if situacao not in SITUACOES_ACERVO:
        situacao = ""
    # Um cartão por título; "Disponíveis" = ao menos 1 exemplar livre, "Emprestados" = todos fora.
    titulos = exemplares.agrupar(livros)
    contagem = {"todos": len(titulos),
                "disponivel": sum(1 for t in titulos if t.exemplares_livres),
                "emprestado": sum(1 for t in titulos if not t.exemplares_livres)}
    if situacao:
        titulos = [t for t in titulos if bool(t.exemplares_livres) == (situacao == "disponivel")]

    def link(**muda):
        """Endereço do acervo mantendo os filtros atuais, trocando só o que for pedido."""
        filtros = {"categoria": atual.pk if atual else "", "q": busca, "situacao": situacao, **muda}
        qs = urlencode({k: v for k, v in filtros.items() if v})
        return "?" + qs if qs else "?"

    opcoes_situacao = [
        {"rotulo": rotulo, "qtd": contagem[chave or "todos"], "ativo": situacao == chave, "url": link(situacao=chave)}
        for chave, rotulo in [("", "Todos"), *SITUACOES_ACERVO.items()]
    ]
    return render(request, "livro/home.html", {
        "livros": titulos,
        "categorias": categorias,
        "categoria_atual": atual,
        "busca": busca,
        "situacao": situacao,
        "opcoes_situacao": opcoes_situacao,
        # categorias e "Limpar" mantêm a situação escolhida
        "sufixo_situacao": f"&situacao={situacao}" if situacao else "",
        "link_limpar": link(q=""),
        "link_todos_livros": link(categoria="", q=""),
        "total_acervo": len(titulos_do_acervo),
        "exemplares_na_lista": sum(t.total_exemplares for t in titulos),
    })


@login_required
def detalhe(request, pk):
    livro = get_object_or_404(Livro.objects.select_related("categoria"), pk=pk)
    copias = exemplares.exemplares_de(livro)
    livres = sum(1 for l in copias if not l.emprestado)
    # Privacidade (LGPD): só o bibliotecário vê quem pegou o livro. O aluno vê "Você" nos
    # próprios empréstimos e "Outro leitor" nos demais; o nome dos outros nem vai para a página.
    ver_nomes = request.user.has_perm("livro.view_emprestimo")
    # O histórico junta todos os exemplares do livro.
    emps = Emprestimo.objects.filter(livro__in=copias)
    historico = list(emps.select_related("usuario") if ver_nomes else emps)
    for e in historico:
        if ver_nomes:
            e.leitor = e.usuario.nome
        else:
            e.leitor = "Você" if e.usuario_id == request.user.pk else "Outro leitor"
    return render(request, "livro/detalhe.html", {
        "livro": livro, "historico": historico, "ver_nomes": ver_nomes,
        "total_exemplares": len(copias), "exemplares_livres": livres,
        "outros_exemplares": [l for l in copias if l.pk != livro.pk],
    })


@login_required
def emprestimos(request):
    meus = request.user.emprestimos.select_related("livro")
    return render(request, "livro/emprestimos.html", {
        "atuais": meus.filter(data_devolucao__isnull=True),
        "finalizados": meus.filter(data_devolucao__isnull=False),
    })


@login_required
@require_POST
def avaliar(request, pk):
    emp = get_object_or_404(Emprestimo, pk=pk, usuario=request.user, data_devolucao__isnull=False)
    try:
        nota = int(request.POST.get("avaliacao", ""))
    except ValueError:
        nota = 0
    if 1 <= nota <= 5:
        emp.avaliacao = nota
        emp.save(update_fields=["avaliacao"])
        messages.success(request, "Avaliação salva.")
    else:
        messages.error(request, "Escolha uma nota de 1 a 5.")
    return redirect("emprestimos")


@login_required
@require_POST
def renovar(request, pk):
    """O aluno renova o próprio empréstimo (no máximo 4 vezes; livro atrasado não renova)."""
    with transaction.atomic():
        emp = get_object_or_404(
            Emprestimo.objects.select_for_update().select_related("livro"), pk=pk, usuario=request.user)
        motivo = emp.motivo_nao_renova()
        if motivo:
            messages.error(request, motivo)
            return redirect("emprestimos")
        emp.renovar()
    nova = timezone.localtime(emp.data_prevista).strftime("%d/%m/%Y")
    messages.success(request, f"“{emp.livro.nome}” renovado! Novo prazo: {nova} "
                              f"({emp.renovacoes} de {emp.MAX_RENOVACOES} renovações).")
    if not emails.agendar(emails.enviar_renovacao, emp):
        messages.warning(request, "O e-mail de confirmação não pôde ser enviado.")
    return redirect("emprestimos")


# --------------------------------------------------------------------------
# Balcão do bibliotecário: empréstimo e devolução
# --------------------------------------------------------------------------

@login_required
def balcao(request):
    if not request.user.has_perm(PERM_BALCAO):
        messages.error(request, "Esta tela é exclusiva do bibliotecário.")
        return redirect("home")
    return render(request, "livro/balcao.html", {
        "alunos": _alunos().order_by("nome"),
        "livros_disponiveis": Livro.objects.filter(emprestado=False).order_by("nome"),
        "livros_emprestados": Livro.objects.filter(emprestado=True).select_related("usuario").order_by("nome"),
    })


@login_required
@require_POST
def api_balcao(request):
    """Registra empréstimo ou devolução. O livro é identificado pela etiqueta (uid_livro)
    ou, enquanto não há etiqueta, pela escolha manual na lista (livro_id).
    Se vierem os dois, o servidor confere se a etiqueta lida é mesmo do livro escolhido
    na lista; se não for, nada é registrado (evita emprestar o livro errado)."""

    def erro(msg, status=400):
        return JsonResponse({"ok": False, "erro": msg}, status=status)

    if not request.user.has_perm(PERM_BALCAO):
        return erro("Somente o bibliotecário pode registrar empréstimos.", 403)
    try:
        dados = json.loads(request.body or b"{}")
    except ValueError:
        return erro("Requisição inválida.")
    if not isinstance(dados, dict):
        return erro("Requisição inválida.")

    acao = dados.get("acao")
    if acao not in ("emprestimo", "devolucao"):
        return erro("Ação inválida.")

    uid_livro = _uid(dados.get("uid_livro"))
    if dados.get("uid_livro") and not uid_livro:
        return erro("Leitura inválida da etiqueta.")
    # Ids chegam do navegador: só aceitamos números inteiros (qualquer outra coisa é recusada).
    livro_id = _id(dados.get("livro_id"))
    if dados.get("livro_id") not in (None, "") and livro_id is None:
        return erro("Livro inválido.")
    if not uid_livro and not livro_id:
        return erro("Informe o livro (aproxime a etiqueta ou escolha na lista).")

    aviso = None
    with transaction.atomic():
        filtro = {"idtag": uid_livro} if uid_livro else {"pk": livro_id}
        livro = Livro.objects.select_for_update().filter(**filtro).first()
        if livro is None:
            return erro(
                "Nenhum livro cadastrado com esta etiqueta. Cadastre a etiqueta do livro no Painel do bibliotecário."
                if uid_livro else "Livro não encontrado.", 404)

        # Conferência: etiqueta lida × livro escolhido na lista.
        if uid_livro and livro_id and livro_id != livro.pk:
            escolhido = Livro.objects.filter(pk=livro_id).first()
            nome_escolhido = escolhido.nome if escolhido else "outro livro"
            return erro(
                f"Livro errado! A etiqueta lida é do livro “{livro.nome}”, mas na lista está "
                f"escolhido “{nome_escolhido}”. Nada foi registrado. Confira o livro e leia a etiqueta de novo.",
                409)

        if acao == "emprestimo":
            usuario_id = _id(dados.get("usuario_id"))
            aluno = (_alunos().filter(pk=usuario_id).first()
                     if usuario_id else None)
            if aluno is None:
                return erro("Escolha o aluno.")
            if livro.emprestado:
                return erro(f"“{livro.nome}” já está emprestado.", 409)
            emp = Emprestimo.objects.create(livro=livro, usuario=aluno, registrado_por=request.user)
            livro.emprestado, livro.usuario = True, aluno
            livro.save(update_fields=["emprestado", "usuario"])
            mensagem = f"“{livro.nome}” emprestado a {aluno.nome}."
        else:
            emp = Emprestimo.objects.filter(livro=livro, data_devolucao__isnull=True).first()
            if emp is None:
                return erro(f"“{livro.nome}” não está emprestado.", 409)
            emp.livro = livro  # já carregado (evita consulta extra ao montar o e-mail)
            emp.data_devolucao = timezone.now()
            emp.save(update_fields=["data_devolucao"])
            livro.emprestado, livro.usuario = False, None
            livro.save(update_fields=["emprestado", "usuario"])
            mensagem = f"“{livro.nome}” devolvido por {emp.usuario.nome}."

    # O e-mail sai depois de gravar; se falhar, o empréstimo continua registrado.
    enviar = emails.enviar_emprestimo if acao == "emprestimo" else emails.enviar_devolucao
    if not emails.agendar(enviar, emp):
        aviso = "O e-mail para o aluno não pôde ser enviado."
    # Mensagem que aparece no Painel, para onde o navegador vai depois de registrar.
    messages.success(request, mensagem)
    if aviso:
        messages.warning(request, aviso)
    return JsonResponse({"ok": True, "mensagem": mensagem, "aviso": aviso})

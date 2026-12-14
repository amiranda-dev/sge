"""Painel do bibliotecário: telas amigáveis para cadastrar livros e categorias,
sem precisar do /admin (que fica só para o técnico)."""
from functools import wraps

from django.contrib import messages
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.forms.models import model_to_dict
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from usuarios.forms import AlunoPainelForm

from . import emails, exemplares
from . import isbn as isbn_api
from .imagens import reduzir_capa
from .forms import CategoriaForm, LivroForm
from .models import Categoria, Emprestimo, Livro
from .views import _alunos, _uid


def exige_perm(perm):
    """Deixa entrar só quem está logado e tem a permissão (grupo Bibliotecário)."""
    def decorador(view):
        @wraps(view)
        def interna(request, *args, **kwargs):
            if not request.user.has_perm(perm):
                messages.error(request, "Esta tela é exclusiva do bibliotecário.")
                return redirect("home")
            return view(request, *args, **kwargs)
        return login_required(interna)
    return decorador


# --------------------------------------------------------------------------
# Início
# --------------------------------------------------------------------------

@exige_perm("livro.view_livro")
def inicio(request):
    abertos = Emprestimo.objects.filter(data_devolucao__isnull=True)
    return render(request, "livro/painel/inicio.html", {
        "aba": "inicio",
        # Títulos = livros diferentes; exemplares = cópias (cada uma com sua etiqueta).
        "total_titulos": len(exemplares.agrupar(Livro.objects.only("pk", "nome", "autor", "isbn", "img", "emprestado"))),
        "total_livros": Livro.objects.count(),
        "sem_etiqueta": Livro.objects.filter(idtag__isnull=True).count(),
        "emprestados": abertos.count(),
        "atrasados": abertos.filter(data_prevista__date__lt=timezone.localdate()).count(),
        "total_categorias": Categoria.objects.count(),
    })


# --------------------------------------------------------------------------
# Livros
# --------------------------------------------------------------------------

@exige_perm("livro.view_livro")
def livros(request):
    q = request.GET.get("q", "").strip()
    categoria = request.GET.get("categoria", "")
    situacao = request.GET.get("situacao", "")

    lista = Livro.objects.select_related("categoria", "usuario")
    if q:
        lista = lista.filter(Q(nome__icontains=q) | Q(autor__icontains=q) | Q(idtag__icontains=q.lower())
                             | Q(isbn__icontains=isbn_api.normalizar(q) or q))
    if categoria.isdigit():
        lista = lista.filter(categoria_id=categoria)
    if situacao == "disponivel":
        lista = lista.filter(emprestado=False)
    elif situacao == "emprestado":
        lista = lista.filter(emprestado=True)
    elif situacao == "sem_etiqueta":
        lista = lista.filter(idtag__isnull=True)

    return render(request, "livro/painel/livros.html", {
        "aba": "livros",
        "livros": lista,
        "categorias": Categoria.objects.all(),
        "q": q, "categoria": categoria, "situacao": situacao,
    })


# Campos copiados ao adicionar mais um exemplar de um livro já cadastrado.
CAMPOS_DO_EXEMPLAR = ["isbn", "nome", "autor", "co_autor", "categoria", "editora",
                      "data_publicacao", "edicao", "numero_paginas", "idioma", "descricao"]


def _salvar_livro(request, livro=None):
    # "+ Exemplar": ?copiar=<pk> preenche o formulário com os dados do livro; só falta a etiqueta.
    origem = None
    if livro is None and str(request.GET.get("copiar", "")).isdigit():
        origem = Livro.objects.filter(pk=request.GET["copiar"]).first()
    inicial = model_to_dict(origem, fields=CAMPOS_DO_EXEMPLAR) if origem else None
    form = LivroForm(request.POST or None, request.FILES or None, instance=livro, initial=inicial)
    if request.method == "POST" and form.is_valid():
        salvo = form.save()
        # O exemplar novo usa a mesma capa (o mesmo arquivo), se não enviaram outra foto.
        if origem and origem.img and not salvo.img and not form.cleaned_data.get("usar_capa_isbn"):
            salvo.img = origem.img.name
            salvo.save(update_fields=["img"])
        # Capa pelo ISBN: só se o bibliotecário marcou e não enviou uma foto própria.
        if form.cleaned_data.get("usar_capa_isbn") and salvo.isbn and not request.FILES.get("img"):
            capa = reduzir_capa(isbn_api.baixar_capa(salvo.isbn) or b"", f"isbn_{salvo.isbn}.jpg")
            if capa:
                salvo.img.save(capa.name, capa, save=True)
            else:
                messages.warning(request, "Não foi possível baixar a capa pelo ISBN. Envie uma foto da capa.")
        if origem:
            total = len(exemplares.exemplares_de(salvo))
            if "salvar_e_novo" in request.POST:  # volta para a mesma tela, já lendo a próxima etiqueta
                messages.success(request, f"Exemplar cadastrado. Agora são {total} exemplares de “{salvo.nome}”. "
                                          "Aproxime a etiqueta do próximo, ou clique em “Terminar”.")
                return redirect(f"{reverse('painel_livro_novo')}?copiar={origem.pk}")
            messages.success(request, f"Exemplar cadastrado. Agora são {total} exemplares de “{salvo.nome}”.")
            return redirect("painel_livros")
        messages.success(request, f"Livro “{salvo.nome}” {'atualizado' if livro else 'cadastrado'} com sucesso.")
        if "salvar_e_novo" in request.POST:
            return redirect("painel_livro_novo")
        return redirect("painel_livros")
    return render(request, "livro/painel/livro_form.html", {
        "aba": "livros", "form": form, "livro": livro, "origem": origem,
        "exemplares_ja_cadastrados": len(exemplares.exemplares_de(origem)) if origem else 0,
        "sem_categorias": not Categoria.objects.exists(),
    })


@exige_perm("livro.add_livro")
def livro_novo(request):
    return _salvar_livro(request)


@exige_perm("livro.change_livro")
def livro_editar(request, pk):
    return _salvar_livro(request, get_object_or_404(Livro, pk=pk))


@exige_perm("livro.delete_livro")
def livro_excluir(request, pk):
    livro = get_object_or_404(Livro, pk=pk)
    # Excluir o livro apagaria o histórico de empréstimos dele; por isso bloqueamos.
    if livro.emprestado:
        motivo = "Este livro está emprestado. Registre a devolução no Balcão antes de excluir."
    elif livro.emprestimos.exists():
        motivo = "Este livro já tem empréstimos registrados. Para não perder o histórico, ele não pode ser excluído."
    else:
        motivo = None

    if request.method == "POST" and motivo is None:
        nome = livro.nome
        livro.delete()
        messages.success(request, f"Livro “{nome}” excluído.")
        return redirect("painel_livros")
    return render(request, "livro/painel/confirmar_exclusao.html", {
        "aba": "livros", "objeto": livro, "tipo": "o livro", "motivo": motivo,
        "voltar": "painel_livros",
    })


@exige_perm("livro.add_livro")
def conferir_etiqueta(request):
    """Diz, logo na leitura, se a etiqueta já pertence a outro livro (o formulário também
    recusa ao salvar; isto só avisa antes). ?livro=<pk> ignora o próprio livro na edição."""
    uid = _uid(request.GET.get("uid", ""))
    if not uid:
        return JsonResponse({"ok": False, "erro": "Etiqueta inválida."}, status=400)
    outros = Livro.objects.filter(idtag=uid)
    atual = request.GET.get("livro", "")
    if atual.isdigit():
        outros = outros.exclude(pk=int(atual))
    outro = outros.first()
    if not outro:
        return JsonResponse({"ok": True, "livre": True})
    return JsonResponse({"ok": True, "livre": False, "livro": outro.nome,
                         "url": reverse("painel_livro_editar", args=[outro.pk])})


@exige_perm("livro.add_livro")
def buscar_isbn(request):
    """Consulta as APIs de ISBN e devolve os dados em JSON para o formulário preencher."""
    isbn = isbn_api.para_13(request.GET.get("isbn"))
    if not isbn:
        return JsonResponse({"ok": False, "erro": "ISBN inválido. Confira os números."}, status=400)
    dados = isbn_api.buscar(isbn)
    if not dados:
        return JsonResponse({"ok": False, "erro": "Livro não encontrado pelo ISBN. Preencha os dados à mão."},
                            status=404)
    # Categoria: só se já existir uma cadastrada com o mesmo nome de um dos assuntos.
    categoria = None
    for assunto in dados.get("assuntos", []):
        categoria = Categoria.objects.filter(nome__iexact=assunto.strip()).first()
        if categoria:
            break
    repetidos = list(Livro.objects.filter(isbn=isbn).values_list("nome", flat=True)[:3])
    return JsonResponse({
        "ok": True, "livro": dados,
        "categoria_id": categoria.pk if categoria else None,
        "ja_cadastrados": repetidos,
    })


# --------------------------------------------------------------------------
# Empréstimos (consulta: o registro continua sendo feito no Balcão)
# --------------------------------------------------------------------------

SITUACOES_EMPRESTIMO = [
    ("atuais", "Atuais"),
    ("atrasados", "Em atraso"),
    ("hoje", "Vencem hoje"),
    ("finalizados", "Finalizados"),
    ("todos", "Todos"),
]


@exige_perm("livro.view_emprestimo")
def emprestimos(request):
    q = request.GET.get("q", "").strip()
    situacao = request.GET.get("situacao", "atuais")
    if situacao not in dict(SITUACOES_EMPRESTIMO):
        situacao = "atuais"
    hoje = timezone.localdate()

    lista = Emprestimo.objects.select_related("livro", "usuario")
    abertos = lista.filter(data_devolucao__isnull=True)
    if situacao == "atuais":
        lista = abertos.order_by("data_prevista")          # quem vence primeiro aparece no topo
    elif situacao == "atrasados":
        lista = abertos.filter(data_prevista__date__lt=hoje).order_by("data_prevista")
    elif situacao == "hoje":
        lista = abertos.filter(data_prevista__date=hoje).order_by("usuario__nome")
    elif situacao == "finalizados":
        lista = lista.filter(data_devolucao__isnull=False).order_by("-data_devolucao")
    else:
        lista = lista.order_by("-data_emprestimo")
    if q:
        lista = lista.filter(Q(livro__nome__icontains=q) | Q(usuario__nome__icontains=q)
                             | Q(usuario__email__icontains=q))

    pagina = Paginator(lista, 30).get_page(request.GET.get("pagina"))
    contagem = {
        "atuais": abertos.count(),
        "atrasados": abertos.filter(data_prevista__date__lt=hoje).count(),
        "hoje": abertos.filter(data_prevista__date=hoje).count(),
    }
    return render(request, "livro/painel/emprestimos.html", {
        "aba": "emprestimos", "pagina": pagina, "q": q, "situacao": situacao,
        "situacoes": SITUACOES_EMPRESTIMO, "contagem": contagem,
    })


# --------------------------------------------------------------------------
# Alunos: o bibliotecário cadastra a conta; o aluno entra com e-mail e senha
# --------------------------------------------------------------------------

@exige_perm("usuarios.view_usuario")
def alunos(request):
    q = request.GET.get("q", "").strip()
    lista = _alunos(so_ativos=False).annotate(
        com_livro=Count("emprestimos", filter=Q(emprestimos__data_devolucao__isnull=True)))
    if q:
        lista = lista.filter(Q(nome__icontains=q) | Q(email__icontains=q))
    pagina = Paginator(lista.order_by("-is_active", "nome"), 30).get_page(request.GET.get("pagina"))
    return render(request, "livro/painel/alunos.html", {"aba": "alunos", "pagina": pagina, "q": q})


@exige_perm("usuarios.add_usuario")
def aluno_novo(request):
    form = AlunoPainelForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        aluno = form.save()
        messages.success(request, f"Aluno “{aluno.nome}” cadastrado. Ele entra no site com o e-mail "
                                  f"{aluno.email} e a senha inicial que você definiu.")
        if not emails.agendar(emails.enviar_conta_criada, aluno):
            messages.warning(request, "O e-mail de boas-vindas não pôde ser enviado.")
        if "salvar_e_novo" in request.POST:
            return redirect("painel_aluno_novo")
        return redirect("painel_alunos")
    return render(request, "livro/painel/aluno_form.html", {"aba": "alunos", "form": form})


@exige_perm("usuarios.change_usuario")
def aluno_editar(request, pk):
    aluno = get_object_or_404(_alunos(so_ativos=False), pk=pk)  # nunca edita bibliotecário/admin por aqui
    form = AlunoPainelForm(request.POST or None, instance=aluno)
    if request.method == "POST" and form.is_valid():
        form.save()
        msg = f"Dados de “{aluno.nome}” atualizados."
        if form.cleaned_data.get("senha"):
            msg += " Senha alterada: informe a nova senha ao aluno."
            emails.agendar(emails.enviar_senha_alterada, aluno, True)  # aviso de segurança ao aluno
        messages.success(request, msg)
        return redirect("painel_alunos")
    return render(request, "livro/painel/aluno_form.html", {"aba": "alunos", "form": form, "aluno": aluno})


# --------------------------------------------------------------------------
# Categorias
# --------------------------------------------------------------------------

@exige_perm("livro.view_categoria")
def categorias(request):
    form = CategoriaForm(request.POST or None)
    if request.method == "POST":
        if not request.user.has_perm("livro.add_categoria"):
            messages.error(request, "Você não tem permissão para cadastrar categorias.")
            return redirect("painel_categorias")
        if form.is_valid():
            cat = form.save()
            messages.success(request, f"Categoria “{cat.nome}” cadastrada.")
            return redirect("painel_categorias")
    return render(request, "livro/painel/categorias.html", {
        "aba": "categorias",
        "form": form,
        "categorias": Categoria.objects.annotate(qtd=Count("livros")),
    })


@exige_perm("livro.change_categoria")
def categoria_editar(request, pk):
    cat = get_object_or_404(Categoria, pk=pk)
    form = CategoriaForm(request.POST or None, instance=cat)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Categoria “{cat.nome}” atualizada.")
        return redirect("painel_categorias")
    return render(request, "livro/painel/categoria_form.html", {"aba": "categorias", "form": form, "categoria": cat})


@exige_perm("livro.delete_categoria")
def categoria_excluir(request, pk):
    cat = get_object_or_404(Categoria, pk=pk)
    qtd = cat.livros.count()
    motivo = (f"Esta categoria tem {qtd} livro(s). Mude a categoria desses livros antes de excluir."
              if qtd else None)
    if request.method == "POST" and motivo is None:
        nome = cat.nome
        cat.delete()
        messages.success(request, f"Categoria “{nome}” excluída.")
        return redirect("painel_categorias")
    return render(request, "livro/painel/confirmar_exclusao.html", {
        "aba": "categorias", "objeto": cat, "tipo": "a categoria", "motivo": motivo,
        "voltar": "painel_categorias",
    })

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import CadastroForm, LoginForm


def pagina_inicial(usuario):
    """Bibliotecário entra direto no Painel; aluno vai para o acervo."""
    return "painel" if usuario.has_perm("livro.view_livro") else "home"


AVISO_SEM_CADASTRO = "Procure o bibliotecário para realizar o seu cadastro."


def cadastro(request):
    if request.user.is_authenticated:
        return redirect(pagina_inicial(request.user))
    if not settings.CADASTRO_PELO_ALUNO:
        messages.info(request, AVISO_SEM_CADASTRO)
        return redirect("login")
    form = CadastroForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        usuario = form.save()
        from livro import emails
        emails.agendar(emails.enviar_boas_vindas, usuario)
        messages.success(request, "Cadastro realizado! Faça login para continuar.")
        return redirect("login")
    return render(request, "usuarios/cadastro.html", {"form": form})


def entrar(request):
    if request.user.is_authenticated:
        return redirect(pagina_inicial(request.user))
    form = LoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        login(request, form.user)
        if form.cleaned_data.get("manter_conectado"):
            request.session.set_expiry(settings.SESSAO_MANTER_CONECTADO_DIAS * 24 * 60 * 60)
        else:
            request.session.set_expiry(0)  # acaba ao fechar o navegador
        proximo = request.GET.get("next")
        # Só segue o "next" se for um endereço do próprio site (evita redirecionar para sites externos).
        if proximo and url_has_allowed_host_and_scheme(proximo, {request.get_host()}, request.is_secure()):
            return redirect(proximo)
        return redirect(pagina_inicial(form.user))
    return render(request, "usuarios/login.html", {"form": form, "cadastro_aberto": settings.CADASTRO_PELO_ALUNO, "dias_conectado": settings.SESSAO_MANTER_CONECTADO_DIAS})


@login_required
def alterar_senha(request):
    """O usuário troca a própria senha (ex.: a senha inicial dada pelo bibliotecário)."""
    form = PasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        usuario = form.save()
        update_session_auth_hash(request, usuario)  # continua logado depois de trocar
        from livro import emails
        emails.agendar(emails.enviar_senha_alterada, usuario)  # aviso de segurança por e-mail
        messages.success(request, "Senha alterada com sucesso. Enviamos um aviso para o seu e-mail.")
        return redirect(pagina_inicial(usuario))
    return render(request, "usuarios/senha.html", {"form": form})


@require_POST
def sair(request):
    logout(request)
    return redirect("login")

import re

from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password

from . import limite_login
from .models import Usuario


class CadastroForm(forms.ModelForm):
    senha = forms.CharField(
        label="Senha", widget=forms.PasswordInput(attrs={"placeholder": "Senha..."})
    )

    class Meta:
        model = Usuario
        fields = ["nome", "email", "matricula", "serie"]
        labels = {"nome": "Nome completo", "email": "E-mail"}
        widgets = {
            "nome": forms.TextInput(attrs={"placeholder": "Nome..."}),
            "email": forms.EmailInput(attrs={"placeholder": "E-mail..."}),
            "matricula": forms.TextInput(attrs={"placeholder": "ex.: 2024001", "autocomplete": "off"}),
            "serie": forms.RadioSelect,
        }
        error_messages = {"matricula": {"unique": "Esta matrícula já está cadastrada."}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # No cadastro do aluno, matrícula e série são obrigatórias (a turma não é pedida).
        for campo in ("matricula", "serie"):
            self.fields[campo].required = True
        self.fields["serie"].choices = Usuario.SERIES  # sem a opção vazia “---------”

    def clean_matricula(self):
        matricula = self.cleaned_data["matricula"].strip()
        if not re.fullmatch(r"[0-9A-Za-z./-]{3,20}", matricula):
            raise forms.ValidationError("Matrícula inválida. Use só números e letras, sem espaços.")
        return matricula

    def clean_email(self):
        # Guarda sempre em minúsculo: "Ana@Gmail.com" e "ana@gmail.com" são o mesmo e-mail.
        email = self.cleaned_data["email"].strip().lower()
        if Usuario.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Este e-mail já está cadastrado.")
        return email

    def clean(self):
        dados = super().clean()
        senha = dados.get("senha")
        if senha:
            # Passa nome e e-mail para a regra "senha parecida com seus dados" funcionar.
            aluno = Usuario(nome=dados.get("nome", ""), email=dados.get("email", ""))
            try:
                validate_password(senha, user=aluno)
            except forms.ValidationError as erro:
                self.add_error("senha", erro)
        return dados

    def save(self, commit=True):
        user = super().save(commit=False)
        if self.cleaned_data.get("senha"):  # na edição, senha vazia = manter a atual
            user.set_password(self.cleaned_data["senha"])
            limite_login.limpar(user.email)  # senha nova desfaz um bloqueio por tentativas
        if commit:
            user.save()
        return user


class AlunoPainelForm(CadastroForm):
    """Cadastro/edição do aluno feito pelo bibliotecário no Painel.
    Na criação, a senha inicial é obrigatória (o bibliotecário informa ao aluno);
    na edição, só muda a senha se uma nova for digitada (ex.: aluno esqueceu)."""

    class Meta(CadastroForm.Meta):
        fields = CadastroForm.Meta.fields + ["is_active"]
        labels = {**CadastroForm.Meta.labels, "is_active": "Conta ativa (pode entrar no site e pegar livros)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        senha = self.fields["senha"]
        senha.widget = forms.PasswordInput(attrs={"autocomplete": "new-password"})
        if self.instance.pk:
            senha.required = False
            senha.label = "Nova senha"
            senha.help_text = "Deixe em branco para manter a senha atual. Use se o aluno esqueceu a senha."
        else:
            senha.label = "Senha inicial"
            senha.help_text = ("Informe esta senha ao aluno pessoalmente. Ele entra com o e-mail e esta senha "
                               "e pode trocá-la em Menu → Alterar senha.")
            del self.fields["is_active"]  # conta nova já nasce ativa


class LoginForm(forms.Form):
    email = forms.EmailField(label="Email", widget=forms.EmailInput(attrs={"placeholder": "E-mail..."}))
    senha = forms.CharField(label="Senha", widget=forms.PasswordInput(attrs={"placeholder": "Senha..."}))
    manter_conectado = forms.BooleanField(label="Manter conectado", required=False)

    def clean(self):
        dados = super().clean()
        email, senha = dados.get("email"), dados.get("senha")
        if email and senha:
            minutos = limite_login.minutos_bloqueado(email)
            if minutos:
                raise forms.ValidationError(
                    f"Muitas tentativas com senha errada. Por segurança, o acesso a este e-mail está "
                    f"bloqueado por {minutos} minuto(s). Tente de novo mais tarde ou procure o bibliotecário.")
            # Acha o e-mail sem ligar para maiúsculas (contas antigas podem ter maiúscula).
            conta = Usuario.objects.filter(email__iexact=email.strip()).first()
            self.user = authenticate(email=conta.email if conta else email.lower(), password=senha)
            if self.user is None:
                raise forms.ValidationError("E-mail ou senha incorretos.")
        return dados

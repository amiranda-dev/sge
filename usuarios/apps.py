from django.apps import AppConfig


class UsuariosConfig(AppConfig):
    name = "usuarios"

    def ready(self):
        # Conta as senhas erradas e zera a contagem quando o login dá certo.
        from django.contrib.auth.signals import user_logged_in, user_login_failed

        from . import limite_login

        def falhou(sender, credentials, **kwargs):
            limite_login.registrar_falha(credentials.get("email") or credentials.get("username"))

        def entrou(sender, user, **kwargs):
            limite_login.limpar(user.email)

        user_login_failed.connect(falhou, dispatch_uid="limite_login_falhou")
        user_logged_in.connect(entrou, dispatch_uid="limite_login_entrou")

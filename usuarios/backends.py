"""Login por e-mail com limite de tentativas (vale para o site e para o /admin/)."""
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.core.exceptions import PermissionDenied

from . import limite_login


class BackendComLimite(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        email = username if username is not None else kwargs.get(get_user_model().USERNAME_FIELD)
        if limite_login.minutos_bloqueado(email):
            # Bloqueado: recusa sem nem conferir a senha (assim a força bruta não avança).
            raise PermissionDenied
        return super().authenticate(request, username=username, password=password, **kwargs)

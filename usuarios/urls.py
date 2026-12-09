from django.urls import path

from . import views

urlpatterns = [
    path("cadastro/", views.cadastro, name="cadastro"),
    path("login/", views.entrar, name="login"),
    path("sair/", views.sair, name="sair"),
    path("senha/", views.alterar_senha, name="alterar_senha"),
]

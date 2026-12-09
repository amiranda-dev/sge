from django.apps import AppConfig
from django.db.models.signals import post_migrate


def criar_grupo_bibliotecario(sender, **kwargs):
    """Perfil 1 (bibliotecário): CRUD de livros, categorias, usuários e empréstimos."""
    from django.contrib.auth.models import Group, Permission

    grupo, _ = Group.objects.get_or_create(name="Bibliotecário")
    modelos = ["livro", "categoria", "emprestimo", "usuario"]
    acoes = ["add", "change", "delete", "view"]
    codigos = [f"{a}_{m}" for m in modelos for a in acoes]
    perms = Permission.objects.filter(codename__in=codigos)
    grupo.permissions.set(perms)


class LivroConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "livro"

    def ready(self):
        post_migrate.connect(criar_grupo_bibliotecario, sender=self)

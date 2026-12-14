from django.apps import AppConfig
from django.db.models.signals import post_delete, post_migrate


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
        # Empréstimo apagado (no /admin/ ou junto com o aluno): o livro volta a ficar disponível.
        from .models import Emprestimo, _emprestimo_apagado
        post_delete.connect(_emprestimo_apagado, sender=Emprestimo, dispatch_uid="emprestimo_apagado")

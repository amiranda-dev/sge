from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Usuario


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    ordering = ("nome",)
    list_display = ("nome", "email", "matricula", "serie", "turma", "is_staff")
    list_filter = ("serie", "turma", "is_staff")
    search_fields = ("nome", "email", "matricula", "idtag")
    fieldsets = (
        (None, {"fields": ("idtag", "img", "nome", "email", "password")}),
        ("Dados escolares", {"fields": ("matricula", "serie", "turma")}),
        ("Permissões", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
    )
    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": ("nome", "email", "idtag", "password1", "password2"),
        }),
    )

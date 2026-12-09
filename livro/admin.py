from django.contrib import admin

from .models import Categoria, Emprestimo, Livro


@admin.register(Categoria)
class CategoriaAdmin(admin.ModelAdmin):
    search_fields = ("nome",)


@admin.register(Livro)
class LivroAdmin(admin.ModelAdmin):
    list_display = ("nome", "autor", "categoria", "idtag", "emprestado", "usuario")
    list_filter = ("categoria", "emprestado", "idioma")
    search_fields = ("nome", "autor", "idtag")


@admin.register(Emprestimo)
class EmprestimoAdmin(admin.ModelAdmin):
    list_display = ("livro", "usuario", "data_emprestimo", "data_prevista", "renovacoes", "data_devolucao", "avaliacao")
    list_filter = ("data_devolucao",)
    search_fields = ("livro__nome", "usuario__nome")
    readonly_fields = ("lembrete_enviado", "lembrete_dia_enviado", "atraso_enviado", "registrado_por")

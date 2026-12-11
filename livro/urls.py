from django.urls import path

from . import views, views_painel, views_tarefas

urlpatterns = [
    path("", views.home, name="home"),
    path("livro/<int:pk>/", views.detalhe, name="detalhe"),
    path("emprestimos/", views.emprestimos, name="emprestimos"),
    path("emprestimos/<int:pk>/avaliar/", views.avaliar, name="avaliar"),
    path("emprestimos/<int:pk>/renovar/", views.renovar, name="renovar"),
    path("balcao/", views.balcao, name="balcao"),
    path("api/balcao/", views.api_balcao, name="api_balcao"),
    path("tarefas/lembretes/", views_tarefas.lembretes, name="tarefa_lembretes"),

    # Painel do bibliotecário
    path("painel/", views_painel.inicio, name="painel"),
    path("painel/livros/", views_painel.livros, name="painel_livros"),
    path("painel/livros/novo/", views_painel.livro_novo, name="painel_livro_novo"),
    path("painel/isbn/", views_painel.buscar_isbn, name="painel_buscar_isbn"),
    path("painel/etiqueta/", views_painel.conferir_etiqueta, name="painel_conferir_etiqueta"),
    path("painel/livros/<int:pk>/editar/", views_painel.livro_editar, name="painel_livro_editar"),
    path("painel/livros/<int:pk>/excluir/", views_painel.livro_excluir, name="painel_livro_excluir"),
    path("painel/emprestimos/", views_painel.emprestimos, name="painel_emprestimos"),
    path("painel/alunos/", views_painel.alunos, name="painel_alunos"),
    path("painel/alunos/novo/", views_painel.aluno_novo, name="painel_aluno_novo"),
    path("painel/alunos/<int:pk>/editar/", views_painel.aluno_editar, name="painel_aluno_editar"),
    path("painel/categorias/", views_painel.categorias, name="painel_categorias"),
    path("painel/categorias/<int:pk>/editar/", views_painel.categoria_editar, name="painel_categoria_editar"),
    path("painel/categorias/<int:pk>/excluir/", views_painel.categoria_excluir, name="painel_categoria_excluir"),
]

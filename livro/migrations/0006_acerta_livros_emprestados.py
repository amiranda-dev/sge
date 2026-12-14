from django.db import migrations


def acertar(apps, schema_editor):
    """Corrige livros marcados como "emprestado" cujo empréstimo foi apagado pelo /admin/
    (e o contrário). Só mexe nos livros que estão errados."""
    Livro = apps.get_model("livro", "Livro")
    Emprestimo = apps.get_model("livro", "Emprestimo")
    for livro in Livro.objects.all().only("pk", "emprestado", "usuario_id"):
        aberto = (Emprestimo.objects.filter(livro_id=livro.pk, data_devolucao__isnull=True)
                  .order_by("-data_emprestimo").first())
        emprestado, usuario_id = aberto is not None, aberto.usuario_id if aberto else None
        if (livro.emprestado, livro.usuario_id) != (emprestado, usuario_id):
            Livro.objects.filter(pk=livro.pk).update(emprestado=emprestado, usuario_id=usuario_id)


class Migration(migrations.Migration):
    dependencies = [("livro", "0005_isbn")]
    operations = [migrations.RunPython(acertar, migrations.RunPython.noop)]

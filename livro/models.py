from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

from .prazos import calcular_prazo


class Categoria(models.Model):
    nome = models.CharField("Nome", max_length=100, unique=True)

    class Meta:
        verbose_name = "Categoria"
        verbose_name_plural = "Categorias"
        ordering = ["nome"]

    def __str__(self):
        return self.nome


class Livro(models.Model):
    IDIOMAS = [
        ("PT-BR", "Portugues-BR"),
        ("EN", "Ingles"),
        ("ES", "Espanhol"),
    ]

    idtag = models.CharField(
        "Idtag", max_length=32, blank=True, null=True, unique=True,
        help_text="UID da etiqueta RFID colada no livro (ex.: 5687ebc2).",
    )
    isbn = models.CharField(
        "ISBN", max_length=13, blank=True, db_index=True,
        help_text="ISBN-13 (o número do código de barras, começa com 978 ou 979).",
    )
    img = models.ImageField("Img", upload_to="capa_livro/", blank=True, null=True)
    nome = models.CharField("Nome", max_length=200)
    autor = models.CharField("Autor", max_length=150)
    co_autor = models.CharField("Co autor", max_length=150, blank=True)
    data_cadastro = models.DateField("Data cadastro", default=timezone.localdate)
    editora = models.CharField("Editora", max_length=150, blank=True)
    data_publicacao = models.DateField("Data publicacao", default=timezone.localdate)
    numero_paginas = models.PositiveIntegerField("Numero paginas", blank=True, null=True)
    edicao = models.PositiveIntegerField("Edicao", default=1)
    idioma = models.CharField("Idioma", max_length=10, choices=IDIOMAS, default="PT-BR")
    descricao = models.TextField("Descricao", blank=True)
    emprestado = models.BooleanField("Emprestado", default=False)
    categoria = models.ForeignKey(
        Categoria, verbose_name="Categoria", on_delete=models.PROTECT, related_name="livros"
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="Usuario", on_delete=models.SET_NULL,
        null=True, blank=True, related_name="livros_emprestados",
        help_text="Quem está com o livro agora.",
    )

    class Meta:
        verbose_name = "Livro"
        verbose_name_plural = "Livros"
        ordering = ["nome"]

    def save(self, *args, **kwargs):
        if self.idtag:
            self.idtag = self.idtag.strip().lower()
        else:
            self.idtag = None
        super().save(*args, **kwargs)

    def __str__(self):
        return self.nome


def sincronizar_livro(livro_id):
    """Acerta o "Emprestado" e o "Com quem está" do livro pelos empréstimos em aberto.
    Usado quando um empréstimo é apagado ou editado fora do Balcão (ex.: pelo /admin/)."""
    aberto = (Emprestimo.objects.filter(livro_id=livro_id, data_devolucao__isnull=True)
              .order_by("-data_emprestimo").first())
    Livro.objects.filter(pk=livro_id).update(
        emprestado=aberto is not None, usuario_id=aberto.usuario_id if aberto else None)


def _emprestimo_apagado(sender, instance, **kwargs):
    sincronizar_livro(instance.livro_id)


class Emprestimo(models.Model):
    livro = models.ForeignKey(Livro, on_delete=models.CASCADE, related_name="emprestimos")
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="emprestimos"
    )
    data_emprestimo = models.DateTimeField("Data emprestimo", default=timezone.now)
    data_prevista = models.DateTimeField(
        "Devolver ate", blank=True, null=True,
        help_text="Prazo de devolução. Se vazio, é calculado pelo prazo padrão.",
    )
    data_devolucao = models.DateTimeField("Data devolucao", blank=True, null=True)
    avaliacao = models.PositiveSmallIntegerField("Avaliacao", blank=True, null=True)
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="Registrado por", on_delete=models.SET_NULL,
        null=True, blank=True, related_name="emprestimos_registrados",
    )
    lembrete_enviado = models.BooleanField("Lembrete da véspera enviado", default=False)
    lembrete_dia_enviado = models.BooleanField("Lembrete do dia enviado", default=False)
    atraso_enviado = models.BooleanField("Aviso de atraso enviado", default=False)
    renovacoes = models.PositiveSmallIntegerField("Renovações", default=0)

    MAX_RENOVACOES = 4

    class Meta:
        verbose_name = "Emprestimo"
        verbose_name_plural = "Emprestimos"
        ordering = ["-data_emprestimo"]

    def save(self, *args, **kwargs):
        if self.data_prevista is None:
            # 7 dias; se cair em fim de semana ou feriado, vai para o próximo dia útil (até 23:59).
            self.data_prevista = calcular_prazo(self.data_emprestimo)
        super().save(*args, **kwargs)

    @property
    def finalizado(self):
        return self.data_devolucao is not None

    @property
    def atrasado(self):
        """Atrasado só a partir do dia seguinte ao prazo (o aluno pode devolver até o fim do dia)."""
        return (not self.finalizado and self.data_prevista is not None
                and timezone.localdate() > timezone.localtime(self.data_prevista).date())

    @property
    def dias_atraso(self):
        """Quantos dias se passaram depois do prazo (0 se não está atrasado)."""
        if not self.atrasado:
            return 0
        return (timezone.localdate() - timezone.localtime(self.data_prevista).date()).days

    @property
    def vence_hoje(self):
        return (not self.finalizado and self.data_prevista is not None
                and timezone.localtime(self.data_prevista).date() == timezone.localdate())

    @property
    def renovacoes_restantes(self):
        return max(self.MAX_RENOVACOES - self.renovacoes, 0)

    @property
    def renovacao_liberada_em(self):
        """Primeiro dia em que o aluno pode renovar (RENOVACAO_LIBERA_DIAS_ANTES antes do prazo)."""
        if self.data_prevista is None:
            return None
        dias = getattr(settings, "RENOVACAO_LIBERA_DIAS_ANTES", 1)
        return timezone.localtime(self.data_prevista).date() - timedelta(days=dias)

    def motivo_nao_renova(self):
        """Por que não pode renovar (ou None se pode)."""
        if self.finalizado:
            return "Este empréstimo já foi finalizado."
        if self.atrasado:
            return "Livro em atraso não pode ser renovado. Devolva-o ao bibliotecário."
        if self.renovacoes >= self.MAX_RENOVACOES:
            return f"Você já renovou este livro {self.MAX_RENOVACOES} vezes (o máximo)."
        libera = self.renovacao_liberada_em
        if libera and timezone.localdate() < libera:
            dias = getattr(settings, "RENOVACAO_LIBERA_DIAS_ANTES", 1)
            quando = "no último dia do prazo" if dias == 0 else (
                "1 dia antes do prazo" if dias == 1 else f"{dias} dias antes do prazo")
            return (f"A renovação fica liberada a partir de {libera:%d/%m} ({quando}). "
                    "Você vai receber um e-mail lembrando.")
        return None

    def renovar(self):
        """Novo prazo = prazo atual + 7 dias (em dia útil). Zera os lembretes.
        Assim cada renovação sempre ganha 7 dias, mesmo se feita no dia do empréstimo.
        (Sem prazo registrado, conta a partir de hoje.)"""
        base = self.data_prevista if self.data_prevista and self.data_prevista > timezone.now() else timezone.now()
        self.data_prevista = calcular_prazo(base)
        self.renovacoes += 1
        self.lembrete_enviado = self.lembrete_dia_enviado = self.atraso_enviado = False
        self.save(update_fields=["data_prevista", "renovacoes", "lembrete_enviado",
                                 "lembrete_dia_enviado", "atraso_enviado"])

    @property
    def duracao(self):
        fim = self.data_devolucao or timezone.now()
        delta = fim - self.data_emprestimo
        horas, resto = divmod(delta.seconds, 3600)
        minutos, segundos = divmod(resto, 60)
        return f"{delta.days} Dias e {horas:02d}:{minutos:02d}:{segundos:02d}"

    def __str__(self):
        return f"{self.usuario} | {self.livro}"

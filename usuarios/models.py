from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models


class UsuarioManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError("O e-mail é obrigatório.")
        email = self.normalize_email(email)
        user = self.model(email=email, **extra)
        user.set_password(password)  # senha sempre criptografada
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        return self.create_user(email, password, **extra)


class Usuario(AbstractUser):
    """Usuário do sistema (aluno ou bibliotecário). Login por e-mail."""

    SERIES = [
        ("1", "1ª série"),
        ("2", "2ª série"),
        ("3", "3ª série"),
    ]

    username = None
    first_name = None
    last_name = None

    nome = models.CharField("Nome", max_length=150)
    email = models.EmailField("E-mail", unique=True)
    idtag = models.CharField(
        "Idtag", max_length=32, blank=True, null=True, unique=True,
        help_text="UID do cartão RFID do usuário (ex.: b3ae3eac).",
    )
    img = models.ImageField("Img", upload_to="avatar_usuario/", blank=True, null=True)

    # Dados escolares do aluno (vazios para o bibliotecário).
    matricula = models.CharField("Matrícula", max_length=20, blank=True, null=True, unique=True)
    serie = models.CharField("Série", max_length=1, choices=SERIES, blank=True)
    turma = models.CharField("Turma", max_length=10, blank=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["nome"]
    objects = UsuarioManager()

    class Meta:
        verbose_name = "Usuario"
        verbose_name_plural = "Usuarios"

    def save(self, *args, **kwargs):
        if self.idtag:
            self.idtag = self.idtag.strip().lower()
        else:
            self.idtag = None
        self.matricula = (self.matricula or "").strip() or None  # vazio vira NULL (unique permite vários NULL)
        self.turma = (self.turma or "").strip().upper()
        super().save(*args, **kwargs)

    @property
    def serie_turma(self):
        """Ex.: “2ª série · Turma B” (vazio se o aluno ainda não informou)."""
        partes = []
        if self.serie:
            partes.append(self.get_serie_display())
        if self.turma:
            partes.append(f"Turma {self.turma}")
        return " · ".join(partes)

    @property
    def serie_turma_curta(self):
        """Ex.: “2ª B”, usada em listas."""
        if not (self.serie or self.turma):
            return ""
        return f"{self.serie + 'ª' if self.serie else ''} {self.turma}".strip()

    def get_full_name(self):
        return self.nome

    def get_short_name(self):
        return self.nome

    def __str__(self):
        return self.nome

"""Formulários do Painel do bibliotecário (cadastro de livros e categorias)."""
from django import forms

from . import isbn as isbn_api
from .imagens import reduzir_capa
from .models import Categoria, Livro
from .views import _uid


class LivroForm(forms.ModelForm):
    class Meta:
        model = Livro
        fields = [
            "isbn", "idtag", "nome", "autor", "co_autor", "categoria", "editora",
            "data_publicacao", "edicao", "numero_paginas", "idioma", "descricao", "img",
        ]
        labels = {
            "idtag": "Etiqueta RFID (Idtag)",
            "nome": "Título do livro",
            "autor": "Autor",
            "co_autor": "Coautor",
            "categoria": "Categoria",
            "editora": "Editora",
            "data_publicacao": "Data de publicação",
            "edicao": "Edição",
            "numero_paginas": "Número de páginas",
            "idioma": "Idioma",
            "descricao": "Descrição / resumo",
            "img": "Foto da capa",
        }
        help_texts = {
            "idtag": "Clique em “Ler etiqueta” e aproxime o livro da leitora. Pode deixar vazio e preencher depois.",
        }
        widgets = {
            "data_publicacao": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "descricao": forms.Textarea(attrs={"rows": 4}),
        }

    # Aceita até 20 caracteres (com traços/espaços); o clean_isbn guarda só os 13 dígitos.
    isbn = forms.CharField(
        label="ISBN", max_length=20, required=False,
        help_text="Digite ou leia o código de barras do livro e clique em “Buscar pelo ISBN”.",
    )

    # Marcado pelo botão de busca quando a Open Library tem a capa do livro.
    usar_capa_isbn = forms.BooleanField(required=False, label="Usar a capa encontrada pelo ISBN")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["categoria"].empty_label = "Escolha a categoria…"
        self.fields["usar_capa_isbn"].widget.attrs["class"] = "form-check-input"
        # accept: no celular abre a câmera/galeria; data-reduzir-foto: reduz antes do envio (reduzir_foto.js)
        self.fields["img"].widget.attrs.update({"accept": "image/*", "data-reduzir-foto": ""})
        self.fields["isbn"].widget.attrs.update({
            "placeholder": "ex.: 978-85-359-1484-9", "autocomplete": "off", "inputmode": "numeric"})
        self.fields["idtag"].widget.attrs.update({"placeholder": "ex.: 04a1b2c3d4e5f6", "autocomplete": "off"})

    def clean_isbn(self):
        bruto = (self.cleaned_data.get("isbn") or "").strip()
        if not bruto:
            return ""
        isbn = isbn_api.para_13(bruto)
        if not isbn:
            raise forms.ValidationError("ISBN inválido. Confira os números (o último dígito é de verificação).")
        return isbn

    def clean_img(self):
        img = self.cleaned_data.get("img")
        # Só mexe em foto NOVA enviada agora (a capa já salva fica como está).
        if img and hasattr(img, "content_type"):
            menor = reduzir_capa(img, img.name)
            if menor is None:
                raise forms.ValidationError("Não foi possível ler esta imagem. Envie uma foto JPG ou PNG.")
            return menor
        return img

    def clean_idtag(self):
        bruto = (self.cleaned_data.get("idtag") or "").strip()
        if not bruto:
            return None
        uid = _uid(bruto)
        if not uid:
            raise forms.ValidationError(
                "Etiqueta inválida. Use só números e letras de a até f (ex.: 04a1b2c3d4e5f6)."
            )
        outro = Livro.objects.filter(idtag=uid).exclude(pk=self.instance.pk).first()
        if outro:
            raise forms.ValidationError(f"Esta etiqueta já está cadastrada no livro “{outro.nome}”.")
        return uid


class CategoriaForm(forms.ModelForm):
    class Meta:
        model = Categoria
        fields = ["nome"]
        labels = {"nome": "Nome da categoria"}

    def clean_nome(self):
        nome = " ".join(self.cleaned_data["nome"].split())
        if Categoria.objects.filter(nome__iexact=nome).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Já existe uma categoria com este nome.")
        return nome

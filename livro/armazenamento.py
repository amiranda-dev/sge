"""Guarda as fotos das capas no Cloudinary (usado na Vercel, onde o disco é apagado a cada execução).

Só é ativado quando a variável CLOUDINARY_URL existe (ver STORAGES no settings.py).
O Cloudinary lê a CLOUDINARY_URL sozinho; a senha nunca fica no código.

O "nome" guardado no banco é o caminho no Cloudinary com a extensão,
por exemplo "capa_livro/isbn_9788535914849_ab12cd.jpg".
"""
import posixpath
from urllib.request import urlopen

import cloudinary
import cloudinary.uploader
import cloudinary.utils
from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible


@deconstructible
class CloudinaryStorage(Storage):
    def _separa(self, name):
        """'capa_livro/x.jpg' -> ('capa_livro/x', 'jpg')."""
        raiz, ext = posixpath.splitext(name.replace("\\", "/"))
        return raiz, ext.lstrip(".").lower() or None

    def _save(self, name, content):
        raiz, _ = self._separa(name)
        pasta, arquivo = posixpath.split(raiz)
        if hasattr(content, "seek"):
            content.seek(0)
        resp = cloudinary.uploader.upload(
            content,
            folder=pasta or None,
            public_id=arquivo,
            unique_filename=True,   # o Cloudinary acrescenta um sufixo: nunca sobrescreve outra capa
            overwrite=False,
            resource_type="image",
        )
        return f"{resp['public_id']}.{resp['format']}"

    def exists(self, name):
        # Cada envio recebe um nome único no Cloudinary, então não há conflito.
        return False

    def url(self, name):
        raiz, ext = self._separa(name)
        return cloudinary.utils.cloudinary_url(raiz, format=ext, secure=True, resource_type="image")[0]

    def delete(self, name):
        raiz, _ = self._separa(name)
        cloudinary.uploader.destroy(raiz, resource_type="image")

    def _open(self, name, mode="rb"):
        # Usado só pelo comando otimizar_capas: baixa a imagem pelo endereço público.
        with urlopen(self.url(name), timeout=15) as resp:  # noqa: S310 (endereço montado pelo próprio Cloudinary)
            return ContentFile(resp.read(), name=name)

    def size(self, name):
        return len(self._open(name).read())

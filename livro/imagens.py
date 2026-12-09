"""Reduz as fotos de capa antes de gravar.

Uma foto de celular tem 3000×4000 pixels e de 3 a 5 MB, mas o card do acervo mostra a capa com
uns 300 pixels de largura. Guardando no máximo 600×900 (2x o tamanho do card, nítido em telas de
alta resolução) em JPEG, cada capa fica com 40 a 120 KB: a página do acervo abre muito mais rápido.
"""
import io
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageOps

TAMANHO_MAXIMO = (600, 900)  # largura, altura (formato de livro 2:3)
QUALIDADE_JPEG = 82


def reduzir_capa(arquivo, nome="capa.jpg"):
    """Recebe a imagem (arquivo ou bytes) e devolve um JPEG reduzido pronto para o ImageField.
    Devolve None se não for uma imagem válida."""
    try:
        origem = io.BytesIO(arquivo) if isinstance(arquivo, (bytes, bytearray)) else arquivo
        if hasattr(origem, "seek"):
            origem.seek(0)
        with Image.open(origem) as img:
            img = ImageOps.exif_transpose(img)        # foto de celular "deitada" fica em pé
            if img.mode != "RGB":                     # PNG com transparência, AVIF etc.
                fundo = Image.new("RGB", img.size, "white")
                img = img.convert("RGBA")
                fundo.paste(img, mask=img.getchannel("A"))
                img = fundo
            img.thumbnail(TAMANHO_MAXIMO, Image.Resampling.LANCZOS)  # só diminui, nunca aumenta
            saida = io.BytesIO()
            img.save(saida, "JPEG", quality=QUALIDADE_JPEG, optimize=True, progressive=True)
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
    return SimpleUploadedFile(Path(nome).stem[:80] + ".jpg", saida.getvalue(), content_type="image/jpeg")

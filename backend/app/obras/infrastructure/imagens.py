"""Imagens do relatório: fotos reduzidas antes de entrar no PDF e o logo da empresa regravado.

Pillow só aqui, na infraestrutura. Toda imagem é reaberta e regravada: o formato vem dos bytes
(não da extensão), o EXIF sai e o tamanho fica sob controle da memória do container.
"""

from __future__ import annotations

from io import BytesIO

from PIL import Image, ImageOps

FORMATOS_ACEITOS = frozenset({"JPEG", "PNG", "WEBP"})
# Proteção contra decompression bomb (imagem pequena em bytes, gigante em pixels)
PIXELS_MAXIMOS = 40_000_000

LADO_DA_FOTO_NO_PDF = 1000
QUALIDADE_DA_FOTO_NO_PDF = 70
LOGO_LARGURA_MAXIMA = 600
LOGO_ALTURA_MAXIMA = 200


class ImagemInvalida(ValueError):
    """Não é JPEG, PNG ou WEBP, está truncada ou passa do limite de pixels."""


def _abrir(dados: bytes) -> Image.Image:
    try:
        with Image.open(BytesIO(dados)) as conferida:
            formato = conferida.format
            largura, altura = conferida.size
            conferida.verify()
    except Exception as erro:  # UnidentifiedImageError, arquivo truncado…
        raise ImagemInvalida(str(erro)) from None
    if formato not in FORMATOS_ACEITOS or largura * altura > PIXELS_MAXIMOS:
        raise ImagemInvalida(f"{formato} {largura}x{altura}")
    return Image.open(BytesIO(dados))  # o verify() invalida a imagem: reabre para processar


def reduzir_para_o_pdf(dados: bytes) -> bytes:
    """JPEG com o lado maior em até 1000 px. Uma foto de celular (3 a 5 MB) vira uns 100 KB."""
    with _abrir(dados) as img:
        try:
            # JPEG: decodifica já reduzido (1/2, 1/4, 1/8), sem montar a imagem inteira na memória
            img.draft("RGB", (LADO_DA_FOTO_NO_PDF, LADO_DA_FOTO_NO_PDF))
            girada = ImageOps.exif_transpose(img) or img
            girada.thumbnail((LADO_DA_FOTO_NO_PDF, LADO_DA_FOTO_NO_PDF))
            saida = BytesIO()
            girada.convert("RGB").save(saida, format="JPEG", quality=QUALIDADE_DA_FOTO_NO_PDF, optimize=True)
        except Exception as erro:
            raise ImagemInvalida(str(erro)) from None
        return saida.getvalue()


def regravar_logo(dados: bytes) -> bytes:
    """PNG de até 600x200, mantendo a proporção e a transparência."""
    with _abrir(dados) as img:
        try:
            girada = ImageOps.exif_transpose(img) or img
            girada = girada.convert("RGBA" if "A" in girada.getbands() or "transparency" in girada.info else "RGB")
            girada.thumbnail((LOGO_LARGURA_MAXIMA, LOGO_ALTURA_MAXIMA))
            saida = BytesIO()
            girada.save(saida, format="PNG", optimize=True)
        except Exception as erro:
            raise ImagemInvalida(str(erro)) from None
        return saida.getvalue()

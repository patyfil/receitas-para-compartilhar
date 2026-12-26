"""Redução automática da foto enviada: menor, leve e sem metadados.

Toda foto nova de receita passa por aqui antes de ser salva:
- respeita a orientação da foto (EXIF) antes de apagar os metadados,
  para a imagem não ficar virada;
- limita o maior lado a 1600 px;
- recomprime (JPEG qualidade 82; PNG com transparência continua PNG);
- remove todos os metadados (localização, modelo do celular, data etc.),
  porque a imagem é regravada do zero, sem copiar EXIF nenhum.
"""

import io
import os

from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

MAIOR_LADO = 1600
QUALIDADE_JPEG = 82
# Limites de segurança: foto de celular passa folgada; arquivo gigante
# ou imagem com pixels demais (bomba de descompressão) é recusado.
TAMANHO_MAXIMO_BYTES = 20 * 1024 * 1024
PIXELS_MAXIMOS = 50_000_000


def processar_imagem(arquivo):
    """Recebe o arquivo enviado e devolve um ContentFile já reduzido.

    Levanta ValueError se o arquivo não for uma imagem válida.
    """
    tamanho = getattr(arquivo, 'size', None)
    if tamanho is not None and tamanho > TAMANHO_MAXIMO_BYTES:
        raise ValueError('A foto é grande demais (máximo 20 MB).')

    try:
        arquivo.seek(0)
    except (AttributeError, OSError):
        pass

    try:
        with Image.open(arquivo) as imagem_original:
            largura, altura = imagem_original.size
            if largura * altura > PIXELS_MAXIMOS:
                raise ValueError('A foto é grande demais.')
            imagem = ImageOps.exif_transpose(imagem_original)
            imagem.load()
    except (UnidentifiedImageError, OSError, ValueError) as erro:
        raise ValueError('O arquivo enviado não é uma imagem válida.') from erro

    nome_base = os.path.splitext(os.path.basename(arquivo.name or 'foto'))[0] or 'foto'
    saida = io.BytesIO()

    tem_transparencia = imagem.mode in ('RGBA', 'LA') or (
        imagem.mode == 'P' and 'transparency' in imagem.info
    )

    if tem_transparencia:
        imagem = imagem.convert('RGBA')
        imagem.thumbnail((MAIOR_LADO, MAIOR_LADO), Image.LANCZOS)
        # Regravar sem passar exif/pnginfo apaga os metadados.
        imagem.save(saida, format='PNG', optimize=True)
        nome_final = f'{nome_base}.png'
    else:
        imagem = imagem.convert('RGB')
        imagem.thumbnail((MAIOR_LADO, MAIOR_LADO), Image.LANCZOS)
        imagem.save(
            saida,
            format='JPEG',
            quality=QUALIDADE_JPEG,
            optimize=True,
            progressive=True,
        )
        nome_final = f'{nome_base}.jpg'

    return ContentFile(saida.getvalue(), name=nome_final)

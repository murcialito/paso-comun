"""Tapado y recodificación de fotos de avisos con Pillow (historia #427, ADR de #370).

Pillow ya es dependencia y está confinada a `adapters/` (contrato de import-linter, ADR 0074).
Ningún detector ni visión automática (CA8 de #370): las zonas las marca una persona.
"""

import io
from typing import Final

from PIL import Image, ImageDraw, ImageFont, UnidentifiedImageError

from parcel_intel.domain.jpeg_segments import JPEG_MAX_SIDE_PX
from parcel_intel.domain.notice_moderation import (
    PUBLISHED_JPEG_QUALITY,
    REDACTION_FILL,
    RedactionZone,
)
from parcel_intel.ports.photo_redaction import PhotoRedactionError

_MAX_PIXELS: Final = JPEG_MAX_SIDE_PX * JPEG_MAX_SIDE_PX
_GRID_COLOR: Final = (255, 0, 0)
_LABEL_COLOR: Final = (255, 255, 0)


def _open(jpeg: bytes) -> Image.Image:
    """Decodifica un JPEG de hasta 1600 × 1600 px.

    La lista blanca de segmentos la comprueba el caso de uso sobre la entrada (al revisar) y
    sobre la salida; el adapter no la exige para poder tapar también una entrada con
    metadatos (CA3): la salida se reconstruye desde los píxeles.
    """
    previous = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = _MAX_PIXELS
    try:
        image = Image.open(io.BytesIO(jpeg))
        if image.format != "JPEG" or max(image.size) > JPEG_MAX_SIDE_PX:
            raise PhotoRedactionError("La foto no es un JPEG de 1600 px de lado como máximo.")
        image.load()
        return image
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise PhotoRedactionError("No se pudo decodificar la foto.") from None
    finally:
        Image.MAX_IMAGE_PIXELS = previous


class PillowPhotoRedactor:
    def redact(
        self, jpeg: bytes, zones: tuple[RedactionZone, ...], size: tuple[int, int]
    ) -> bytes:
        image = _open(jpeg).convert("RGB")
        width, height = image.size
        if size[0] < 1 or size[1] < 1 or size[0] > width or size[1] > height:
            raise PhotoRedactionError("El tamaño de salida no puede ser mayor que la foto.")
        draw = ImageDraw.Draw(image)
        for number, zone in enumerate(zones, start=1):
            if zone.x1 > width or zone.y1 > height:
                raise PhotoRedactionError(f"La zona {number} sale de la foto.")
            draw.rectangle((zone.x0, zone.y0, zone.x1 - 1, zone.y1 - 1), fill=REDACTION_FILL)
        if size != image.size:
            image = image.resize(size, Image.Resampling.LANCZOS)
        # Imagen nueva desde los píxeles: ningún `info` (ICC, EXIF, comentario) puede heredarse.
        clean = Image.frombytes("RGB", image.size, image.tobytes())
        out = io.BytesIO()
        clean.save(
            out,
            format="JPEG",
            quality=PUBLISHED_JPEG_QUALITY,
            subsampling="4:2:0",
            optimize=False,
            progressive=False,
        )
        return out.getvalue()

    def max_channel(self, jpeg: bytes, boxes: tuple[RedactionZone, ...]) -> tuple[int, ...]:
        image = _open(jpeg).convert("RGB")
        result: list[int] = []
        for box in boxes:
            if box.x1 > image.width or box.y1 > image.height:
                raise PhotoRedactionError("Una caja de comprobación sale de la foto.")
            crop = image.crop((box.x0, box.y0, box.x1, box.y1))
            result.append(max(crop.tobytes()))
        return tuple(result)

    def grid_preview(self, jpeg: bytes, step_px: int = 100) -> bytes:
        if step_px < 10:
            raise PhotoRedactionError("El paso de la cuadrícula debe ser de al menos 10 px.")
        image = _open(jpeg).convert("RGB")
        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default()
        for x in range(0, image.width, step_px):
            draw.line((x, 0, x, image.height), fill=_GRID_COLOR, width=1)
            draw.text((x + 2, 2), str(x), fill=_LABEL_COLOR, font=font)
        for y in range(0, image.height, step_px):
            draw.line((0, y, image.width, y), fill=_GRID_COLOR, width=1)
            draw.text((2, y + 2), str(y), fill=_LABEL_COLOR, font=font)
        out = io.BytesIO()
        image.save(out, format="PNG")
        return out.getvalue()

"""Fotos sintéticas para los tests del tapado (historia #427). Sin red y sin binarios en git."""

import io
import random

from PIL import Image

from parcel_intel.domain.notice_moderation import RedactionZone

_SATURATE = bytes(255 if b >= 128 else 0 for b in range(256))


def noise_image(size: tuple[int, int], seed: int) -> Image.Image:
    """Ruido blanco saturado: cada canal de cada píxel vale 0 o 255 (el peor caso del JPEG)."""
    raw = random.Random(seed).randbytes(size[0] * size[1] * 3).translate(_SATURATE)
    return Image.frombytes("RGB", size, raw)


def gradient_image(size: tuple[int, int]) -> Image.Image:
    width, height = size
    row = bytes((x * 255 // max(width - 1, 1)) for x in range(width) for _ in range(3))
    data = b"".join(
        bytes(min(255, v + y * 60 // max(height, 1)) for v in row) for y in range(height)
    )
    return Image.frombytes("RGB", size, data)


def photo_with_noise_around(
    size: tuple[int, int], zones: tuple[RedactionZone, ...], seed: int, margin: int = 40
) -> Image.Image:
    """Degradado con ruido saturado en cada zona y alrededor (a `margin` px)."""
    image = gradient_image(size)
    noise = noise_image(size, seed)
    for zone in zones:
        box = (
            max(0, zone.x0 - margin),
            max(0, zone.y0 - margin),
            min(size[0], zone.x1 + margin),
            min(size[1], zone.y1 + margin),
        )
        image.paste(noise.crop(box), box[:2])
    return image


def to_jpeg(image: Image.Image, quality: int = 90, **extra: object) -> bytes:
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=quality, **extra)
    return out.getvalue()


def jpeg_markers(data: bytes) -> list[int]:
    """Marcadores de segmento hasta el SOS, para comprobar qué APPn lleva un fichero."""
    markers: list[int] = []
    i = 2
    while i + 4 <= len(data):
        assert data[i] == 0xFF
        marker = data[i + 1]
        markers.append(marker)
        if marker == 0xDA:
            break
        i += 2 + ((data[i + 2] << 8) | data[i + 3])
    return markers

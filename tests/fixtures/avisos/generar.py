"""Genera los JPEG «de cámara» sintéticos de la historia #369 (ver `LEEME.md`).

Uso (una vez; los ficheros generados se versionan y este script queda como procedencia):

    uv run python -I tests/fixtures/avisos/generar.py tests/fixtures/avisos

La imagen es un degradado de 320 × 240 px (sin personas ni lugares). Tras el APP0 JFIF que
escribe Pillow se insertan los metadatos que deja una cámara o un móvil, para comprobar que el
filtro del visor los quita todos:

- APP1 EXIF (big endian) con `Make`, `Model`, `DateTimeOriginal`, `Orientation = 6`, un IFD GPS
  con un punto del océano Atlántico (40° N, 20° W, lejos de cualquier finca) y un IFD1 con una
  miniatura JPEG incrustada;
- APP1 XMP, APP2 ICC_PROFILE, APP13 IPTC (Photoshop 3.0) y COM.

`camara.jpg` es baseline (SOF0) y `camara-progresiva.jpg`, progresiva (SOF2). Son deterministas:
volver a generarlos da los mismos bytes con la misma versión de Pillow.
"""

from __future__ import annotations

import io
import struct
import sys
from pathlib import Path

from PIL import Image

ANCHO, ALTO = 320, 240


def _degradado(ancho: int, alto: int) -> Image.Image:
    imagen = Image.new("RGB", (ancho, alto))
    imagen.putdata(
        [((x * 255) // ancho, (y * 255) // alto, 128) for y in range(alto) for x in range(ancho)]
    )
    return imagen


def _segmento(marcador: int, cuerpo: bytes) -> bytes:
    return bytes([0xFF, marcador]) + struct.pack(">H", len(cuerpo) + 2) + cuerpo


def _racionales(*valores: tuple[int, int]) -> bytes:
    return b"".join(struct.pack(">II", n, d) for n, d in valores)


def _exif(miniatura: bytes) -> bytes:
    """TIFF big endian: IFD0 (Make, Model, Orientation, ExifIFD, GPSIFD) → IFD1 (miniatura)."""
    make = b"Camara de prueba\x00"
    model = b"Modelo 0\x00"
    fecha = b"2026:11:29 10:00:00\x00"
    # Disposición fija: cabecera (8), IFD0 (2 + 5×12 + 4 = 66), datos de IFD0, IFD Exif, GPS, IFD1.
    ifd0 = 8
    datos0 = ifd0 + 66
    make_off = datos0
    model_off = make_off + len(make)
    exif_ifd = model_off + len(model)
    fecha_off = exif_ifd + 2 + 12 + 4
    gps_ifd = fecha_off + len(fecha)
    gps_datos = gps_ifd + 2 + 4 * 12 + 4
    lat_off = gps_datos
    lon_off = lat_off + 24
    ifd1 = lon_off + 24
    mini_off = ifd1 + 2 + 2 * 12 + 4

    def entrada(etiqueta: int, tipo: int, cuenta: int, valor: bytes) -> bytes:
        return struct.pack(">HHI", etiqueta, tipo, cuenta) + valor.ljust(4, b"\x00")

    tiff = b"MM\x00\x2a" + struct.pack(">I", ifd0)
    tiff += struct.pack(">H", 5)
    tiff += entrada(0x010F, 2, len(make), struct.pack(">I", make_off))
    tiff += entrada(0x0110, 2, len(model), struct.pack(">I", model_off))
    tiff += entrada(0x0112, 3, 1, struct.pack(">H", 6))
    tiff += entrada(0x8769, 4, 1, struct.pack(">I", exif_ifd))
    tiff += entrada(0x8825, 4, 1, struct.pack(">I", gps_ifd))
    tiff += struct.pack(">I", ifd1)
    tiff += make + model
    tiff += struct.pack(">H", 1) + entrada(0x9003, 2, len(fecha), struct.pack(">I", fecha_off))
    tiff += struct.pack(">I", 0) + fecha
    tiff += struct.pack(">H", 4)
    tiff += entrada(0x0001, 2, 2, b"N\x00")
    tiff += entrada(0x0002, 5, 3, struct.pack(">I", lat_off))
    tiff += entrada(0x0003, 2, 2, b"W\x00")
    tiff += entrada(0x0004, 5, 3, struct.pack(">I", lon_off))
    tiff += struct.pack(">I", 0)
    tiff += _racionales((40, 1), (0, 1), (0, 1)) + _racionales((20, 1), (0, 1), (0, 1))
    tiff += struct.pack(">H", 2)
    tiff += entrada(0x0201, 4, 1, struct.pack(">I", mini_off))
    tiff += entrada(0x0202, 4, 1, struct.pack(">I", len(miniatura)))
    tiff += struct.pack(">I", 0) + miniatura
    assert len(tiff) == mini_off + len(miniatura)
    return b"Exif\x00\x00" + tiff


def _jpeg(imagen: Image.Image, calidad: int = 85, **opciones: object) -> bytes:
    salida = io.BytesIO()
    imagen.save(salida, "JPEG", quality=calidad, **opciones)
    return salida.getvalue()


def generar(destino: Path) -> list[Path]:
    imagen = _degradado(ANCHO, ALTO)
    miniatura = _jpeg(_degradado(32, 24), calidad=60)
    metadatos = b"".join(
        [
            _segmento(0xE1, _exif(miniatura)),
            _segmento(
                0xE1,
                b"http://ns.adobe.com/xap/1.0/\x00"
                b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><exif:GPSLatitude>40,0N</exif:GPSLatitude>'
                b"</x:xmpmeta>",
            ),
            _segmento(0xE2, b"ICC_PROFILE\x00\x01\x01" + bytes(128)),
            _segmento(0xED, b"Photoshop 3.0\x008BIM\x04\x04\x00\x00\x00\x00\x00\x00"),
            _segmento(0xFE, b"comentario de la camara"),
        ]
    )
    escritos = []
    for nombre, opciones in (
        ("camara.jpg", {}),
        ("camara-progresiva.jpg", {"progressive": True}),
    ):
        base = _jpeg(imagen, **opciones)
        # Pillow escribe SOI + APP0 JFIF de 16 bytes (2 + 18); los metadatos van detrás.
        assert base[:4] == b"\xff\xd8\xff\xe0" and base[4:6] == b"\x00\x10", nombre
        datos = base[:20] + metadatos + base[20:]
        ruta = destino / nombre
        ruta.write_bytes(datos)
        escritos.append(ruta)
    return escritos


if __name__ == "__main__":
    for ruta in generar(Path(sys.argv[1])):
        print(ruta)

"""Extracción del flujo JPEG de un PDF de hoja de renovación, solo con la stdlib
(historia #307, ADR 0074).

Admite exactamente una imagen con `/Filter /DCTDecode` (o `[/DCTDecode]`). Todo lo demás se
rechaza con `SheetPdfFormatError`, nombrando el motivo: ninguna imagen, varias, `/JPXDecode`,
filtros encadenados, `/Decode`, cifrado. El mensaje nunca vuelca bytes del PDF.
"""

import re
from dataclasses import dataclass

from parcel_intel.ports.errors import SheetPdfFormatError

_OBJ_RE = re.compile(rb"(?<![0-9])(\d+)[ \t\r\n]+(\d+)[ \t\r\n]+obj\b")
_STREAM_RE = re.compile(rb"stream(\r\n|\n|\r)")
_LENGTH_DIRECT_RE = re.compile(rb"/Length[ \t\r\n]+(\d+)(?![0-9])(?![ \t\r\n]+\d+[ \t\r\n]+R)")
_LENGTH_REF_RE = re.compile(rb"/Length[ \t\r\n]+(\d+)[ \t\r\n]+(\d+)[ \t\r\n]+R")
_IMAGE_RE = re.compile(rb"/Subtype[ \t\r\n]*/Image(?![A-Za-z0-9])")
_FILTER_RE = re.compile(rb"/Filter[ \t\r\n]*(\[[^\]]*\]|/[A-Za-z0-9]+)")
_DECODE_RE = re.compile(rb"/Decode(?![A-Za-z0-9])")
_PAGE_RE = re.compile(rb"/Type[ \t\r\n]*/Page(?![A-Za-z0-9])")
_ROTATE_RE = re.compile(rb"/Rotate[ \t\r\n]+(-?\d+)")
_ENCRYPT_RE = re.compile(rb"/Encrypt(?![A-Za-z0-9])")
_NAME_RE = re.compile(rb"/([A-Za-z0-9]+)")

_JPEG_START = b"\xff\xd8"
_JPEG_END = b"\xff\xd9"


@dataclass(frozen=True)
class ExtractedJpeg:
    data: bytes
    page_rotate: int


def extract_jpeg(pdf_bytes: bytes) -> ExtractedJpeg:
    if not pdf_bytes.startswith(b"%PDF-"):
        raise SheetPdfFormatError("el fichero no es un PDF")
    if _ENCRYPT_RE.search(pdf_bytes):
        raise SheetPdfFormatError("el PDF está cifrado")

    images: list[tuple[bytes, int, int | None]] = []  # (diccionario, inicio del flujo, longitud)
    rotate = 0
    pos = 0
    while True:
        header = _OBJ_RE.search(pdf_bytes, pos)
        if header is None:
            break
        body_start = header.end()
        end_obj = pdf_bytes.find(b"endobj", body_start)
        stream = _STREAM_RE.search(pdf_bytes, body_start)
        if stream is not None and (end_obj == -1 or stream.start() < end_obj):
            dictionary = pdf_bytes[body_start : stream.start()]
            data_start = stream.end()
            declared = _declared_length(pdf_bytes, dictionary)
            data_end = _stream_end(pdf_bytes, data_start, declared)
            if _IMAGE_RE.search(dictionary):
                images.append((dictionary, data_start, data_end - data_start))
            pos = max(data_end, body_start)
            continue
        if end_obj == -1:
            break
        dictionary = pdf_bytes[body_start:end_obj]
        if _PAGE_RE.search(dictionary):
            found = _ROTATE_RE.search(dictionary)
            if found is not None:
                rotate = int(found.group(1)) % 360
        pos = end_obj + len(b"endobj")

    if not images:
        raise SheetPdfFormatError("el PDF no trae ninguna imagen")
    if len(images) > 1:
        raise SheetPdfFormatError(f"el PDF trae {len(images)} imágenes y se admite una sola")
    dictionary, start, length = images[0]
    assert length is not None
    data = image_stream_bytes(pdf_bytes, dictionary, start, length)
    return ExtractedJpeg(data=data, page_rotate=rotate)


def image_stream_bytes(pdf_bytes: bytes, dictionary: bytes, start: int, length: int) -> bytes:
    """Flujo JPEG de una imagen ya localizada, con las garantías de #307: solo `DCTDecode`
    sin encadenar, sin `/Decode`, y JPEG completo (SOI y EOI). Reutilizado por #537."""
    _check_filter(dictionary)
    if _DECODE_RE.search(dictionary):
        raise SheetPdfFormatError("la imagen lleva /Decode, que invierte o remapea los valores")
    data = pdf_bytes[start : start + length]
    if not data.startswith(_JPEG_START) or not data.rstrip(b"\r\n \t\x00").endswith(_JPEG_END):
        raise SheetPdfFormatError("el flujo de la imagen no es un JPEG completo")
    return data


def _check_filter(dictionary: bytes) -> None:
    found = _FILTER_RE.search(dictionary)
    if found is None:
        raise SheetPdfFormatError("la imagen no declara filtro DCTDecode")
    names = [name.decode("ascii") for name in _NAME_RE.findall(found.group(1))]
    if names == ["DCTDecode"]:
        return
    if "JPXDecode" in names:
        raise SheetPdfFormatError("la imagen es JPXDecode (JPEG 2000), no admitido")
    if "DCTDecode" in names and len(names) > 1:
        raise SheetPdfFormatError("la imagen encadena filtros con DCTDecode, no admitido")
    raise SheetPdfFormatError("la imagen no usa el filtro DCTDecode")


def _declared_length(pdf_bytes: bytes, dictionary: bytes) -> int | None:
    direct = _LENGTH_DIRECT_RE.search(dictionary)
    if direct is not None:
        return int(direct.group(1))
    reference = _LENGTH_REF_RE.search(dictionary)
    if reference is None:
        return None
    target = re.compile(
        rb"(?<![0-9])"
        + reference.group(1)
        + rb"[ \t\r\n]+"
        + reference.group(2)
        + rb"[ \t\r\n]+obj[ \t\r\n]*(\d+)[ \t\r\n]*endobj"
    )
    found = target.search(pdf_bytes)
    return int(found.group(1)) if found is not None else None


def _stream_end(pdf_bytes: bytes, data_start: int, declared: int | None) -> int:
    """Fin del flujo: la longitud declarada si cuadra con `endstream`; si no, la posición de
    `endstream` (los datos deben terminar en FFD9: se comprueba al devolver)."""
    if declared is not None and data_start + declared <= len(pdf_bytes):
        tail = pdf_bytes[data_start + declared : data_start + declared + 4].lstrip(b"\r\n ")
        if tail.startswith(b"endstream"):
            return data_start + declared
    marker = pdf_bytes.find(b"endstream", data_start)
    if marker == -1:
        return len(pdf_bytes)
    end = marker
    if pdf_bytes[end - 2 : end] == b"\r\n":
        end -= 2
    elif pdf_bytes[end - 1 : end] in (b"\n", b"\r"):
        end -= 1
    return end

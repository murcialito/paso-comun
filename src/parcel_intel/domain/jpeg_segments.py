"""Comprobación de una foto JPEG sin decodificarla (historia #427, ADR de #370, ADR 0058 R1).

Es la misma lista blanca de segmentos que aplica el Worker en
`infra/avisos-worker/src/jpeg.js` (historia #368): SOI, APP0 JFIF sin miniatura, DQT, DHT,
DRI, SOF0–SOF2, SOS, RST, EOI y relleno `FF FF`; también entre barridos y nada tras el EOI.
Un test compara las dos implementaciones sobre los mismos bytes. Bucle simple, sin `find`
por cada `FF` (lección de #368). `reason` es un código cerrado, nunca bytes. Solo stdlib.
"""

from dataclasses import dataclass
from typing import Final

JPEG_MAX_BYTES: Final = 1_000_000  # CONTRATO.tope_foto_bytes
JPEG_MAX_SIDE_PX: Final = 1600  # CONTRATO.lado_max_px

REASON_NOT_JPEG: Final = "no_es_jpeg"
REASON_SEGMENT_NOT_ALLOWED: Final = "segmento_no_permitido"
REASON_THUMBNAIL: Final = "miniatura"
REASON_DATA_AFTER_EOI: Final = "datos_tras_eoi"
REASON_TRUNCATED: Final = "truncado"
REASON_DIMENSIONS: Final = "dimensiones"

_SOI: Final = 0xD8
_EOI: Final = 0xD9
_SOS: Final = 0xDA
_APP0: Final = 0xE0
_DQT: Final = 0xDB
_DHT: Final = 0xC4
_DRI: Final = 0xDD
_SOF_ALLOWED: Final = frozenset({0xC0, 0xC1, 0xC2})
_JFIF: Final = b"JFIF\x00"


@dataclass(frozen=True)
class JpegInspection:
    ok: bool
    width: int = 0
    height: int = 0
    reason: str | None = None


def _bad(reason: str) -> JpegInspection:
    return JpegInspection(ok=False, reason=reason)


def _is_rst(marker: int) -> bool:
    return 0xD0 <= marker <= 0xD7


def _entropy_end(data: bytes, start: int) -> int:
    """Índice del `FF` que abre el marcador tras los datos de entropía, o -1."""
    last = len(data) - 1
    i = start
    while i < last:
        if data[i] != 0xFF:
            i += 1
            continue
        nxt = data[i + 1]
        if nxt == 0x00 or _is_rst(nxt):
            i += 2
            continue
        return i
    return -1


def inspect_jpeg(data: bytes) -> JpegInspection:
    """Acepta solo un JPEG de la lista blanca, de lado ≤ 1600 y ≤ 1.000.000 bytes."""
    n = len(data)
    if n > JPEG_MAX_BYTES or n < 4 or data[0] != 0xFF or data[1] != _SOI:
        return _bad(REASON_NOT_JPEG)
    i = 2
    width = height = 0
    with_sof = with_sos = with_app0 = False
    while True:
        if i >= n:
            return _bad(REASON_TRUNCATED)
        if data[i] != 0xFF:
            return _bad(REASON_SEGMENT_NOT_ALLOWED)
        while i < n and data[i] == 0xFF:  # relleno `FF FF` antes de un marcador
            i += 1
        if i >= n:
            return _bad(REASON_TRUNCATED)
        marker = data[i]
        i += 1
        if marker == _EOI:
            if i != n:
                return _bad(REASON_DATA_AFTER_EOI)
            if not with_sof or not with_sos:
                return _bad(REASON_TRUNCATED)
            return JpegInspection(ok=True, width=width, height=height)
        if marker == 0x00 or marker == _SOI or _is_rst(marker):
            return _bad(REASON_SEGMENT_NOT_ALLOWED)
        if i + 2 > n:
            return _bad(REASON_TRUNCATED)
        length = (data[i] << 8) | data[i + 1]
        if length < 2 or i + length > n:
            return _bad(REASON_TRUNCATED)
        if marker == _APP0:
            if with_app0 or with_sof:
                return _bad(REASON_SEGMENT_NOT_ALLOWED)
            if length < 16 or data[i + 2 : i + 7] != _JFIF:
                return _bad(REASON_SEGMENT_NOT_ALLOWED)
            if length != 16 or data[i + 14] != 0 or data[i + 15] != 0:
                return _bad(REASON_THUMBNAIL)
            with_app0 = True
        elif marker in _SOF_ALLOWED:
            if with_sof or length < 8:
                return _bad(REASON_SEGMENT_NOT_ALLOWED)
            height = (data[i + 3] << 8) | data[i + 4]
            width = (data[i + 5] << 8) | data[i + 6]
            if width == 0 or height == 0 or max(width, height) > JPEG_MAX_SIDE_PX:
                return _bad(REASON_DIMENSIONS)
            with_sof = True
        elif marker == _SOS:
            if not with_sof:
                return _bad(REASON_SEGMENT_NOT_ALLOWED)
            end = _entropy_end(data, i + length)
            if end < 0:
                return _bad(REASON_TRUNCATED)
            with_sos = True
            i = end
            continue
        elif marker == _DRI:
            if length != 4:
                return _bad(REASON_SEGMENT_NOT_ALLOWED)
        elif marker != _DQT and marker != _DHT:
            return _bad(REASON_SEGMENT_NOT_ALLOWED)
        i += length

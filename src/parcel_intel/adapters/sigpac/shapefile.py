"""Lectura del ZIP Shapefile de recintos SIGPAC con la librería estándar (historia #239, ADR 0069).

Solo el tipo de forma 5 (polígono) y 0 (forma nula). Del DBF, **lista blanca estricta**: se
recorren los descriptores de campo solo para obtener nombre y longitud y calcular el
desplazamiento de `USO_SIGPAC`; de cada registro se leen únicamente la marca de borrado y los
bytes de ese campo. Ningún otro valor se decodifica ni se copia. La función no admite pedir
otros campos.
"""

import io
import struct
import zipfile
from dataclasses import dataclass

from parcel_intel.ports.errors import SigpacFormatError

USE_FIELD = "USO_SIGPAC"
MAX_MEMBER_BYTES = 500 * 1024 * 1024
"""Un miembro del ZIP que descomprimido pase de esto se rechaza (`SigpacFormatError`)."""

_MEMBERS = ("recinto.shp", "recinto.dbf", "recinto.prj")
_SHP_FILE_CODE = 9994
_NULL_SHAPE = 0
_POLYGON = 5

RawRing = tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class RawRecord:
    """Un registro del Shapefile reducido a la lista blanca, en grados (EPSG:4258).
    `rings` es `None` para una forma nula."""

    record_number: int
    deleted: bool
    use_code: str
    rings: tuple[RawRing, ...] | None


def _basename(name: str) -> str:
    return name.rsplit("/", 1)[-1].lower()


def locate_members(archive: zipfile.ZipFile, ine_code: str) -> dict[str, zipfile.ZipInfo]:
    """Los tres miembros `RECINTO.shp/.dbf/.prj` por nombre base, sin distinguir mayúsculas.
    El PDF y cualquier otro miembro se ignoran."""
    located: dict[str, zipfile.ZipInfo] = {}
    for wanted in _MEMBERS:
        hits = [info for info in archive.infolist() if _basename(info.filename) == wanted]
        if len(hits) != 1:
            raise SigpacFormatError(
                ine_code, f"el ZIP no trae exactamente un {wanted.upper()} ({len(hits)})"
            )
        if hits[0].file_size > MAX_MEMBER_BYTES:
            raise SigpacFormatError(
                ine_code, f"{wanted.upper()} pasa de {MAX_MEMBER_BYTES} bytes descomprimido"
            )
        located[wanted] = hits[0]
    return located


def check_recinto_zip(content: bytes, ine_code: str) -> None:
    """`validate` de la caché: un ZIP truncado o un HTML de error nunca se cachea."""
    if not zipfile.is_zipfile(io.BytesIO(content)):
        raise SigpacFormatError(ine_code, "la descarga no es un ZIP")
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        locate_members(archive, ine_code)


def check_prj(text: str, ine_code: str) -> None:
    """Solo ETRS89 geográficas en grados (EPSG:4258); cualquier otra cosa es error (CA2)."""
    normalized = text.strip()
    if not (
        normalized.startswith("GEOGCS[")
        and ("D_ETRS_1989" in normalized or '"ETRS89"' in normalized)
        and 'UNIT["Degree"' in normalized
    ):
        raise SigpacFormatError(
            ine_code, "el .prj no es ETRS89 en coordenadas geográficas (EPSG:4258)"
        )


def _read_shp(data: bytes, ine_code: str) -> list[tuple[RawRing, ...] | None]:
    if len(data) < 100:
        raise SigpacFormatError(ine_code, "RECINTO.shp sin cabecera")
    (file_code,) = struct.unpack_from(">i", data, 0)
    (shape_type,) = struct.unpack_from("<i", data, 32)
    if file_code != _SHP_FILE_CODE:
        raise SigpacFormatError(ine_code, "RECINTO.shp no es un Shapefile")
    if shape_type not in (_NULL_SHAPE, _POLYGON):
        raise SigpacFormatError(ine_code, f"tipo de forma {shape_type} no admitido")
    shapes: list[tuple[RawRing, ...] | None] = []
    offset = 100
    while offset < len(data):
        if offset + 8 > len(data):
            raise SigpacFormatError(ine_code, "RECINTO.shp truncado")
        _, content_words = struct.unpack_from(">ii", data, offset)
        start = offset + 8
        end = start + 2 * content_words
        if end > len(data) or content_words < 2:
            raise SigpacFormatError(ine_code, "RECINTO.shp truncado")
        (record_type,) = struct.unpack_from("<i", data, start)
        if record_type == _NULL_SHAPE:
            shapes.append(None)
        elif record_type == _POLYGON:
            shapes.append(_read_polygon(data, start, end, ine_code))
        else:
            raise SigpacFormatError(ine_code, f"tipo de forma {record_type} no admitido")
        offset = end
    return shapes


def _read_polygon(data: bytes, start: int, end: int, ine_code: str) -> tuple[RawRing, ...]:
    if start + 44 > end:
        raise SigpacFormatError(ine_code, "registro de polígono truncado")
    num_parts, num_points = struct.unpack_from("<ii", data, start + 36)
    parts_at = start + 44
    points_at = parts_at + 4 * num_parts
    if num_parts < 0 or num_points < 0 or points_at + 16 * num_points > end:
        raise SigpacFormatError(ine_code, "registro de polígono truncado")
    starts = list(struct.unpack_from(f"<{num_parts}i", data, parts_at))
    coords = struct.unpack_from(f"<{2 * num_points}d", data, points_at)
    points = [(coords[2 * i], coords[2 * i + 1]) for i in range(num_points)]
    bounds = [*starts, num_points]
    if any(a < 0 or a > b for a, b in zip(bounds, bounds[1:], strict=False)):
        raise SigpacFormatError(ine_code, "índices de partes no válidos en un polígono")
    return tuple(tuple(points[a:b]) for a, b in zip(bounds, bounds[1:], strict=False) if b > a)


def _read_dbf_uses(data: bytes, ine_code: str) -> list[tuple[bool, str]]:
    """`(borrado, USO_SIGPAC)` por registro. Ningún otro campo se decodifica."""
    if len(data) < 32:
        raise SigpacFormatError(ine_code, "RECINTO.dbf sin cabecera")
    num_records, header_length, record_length = struct.unpack_from("<IHH", data, 4)
    offset_in_record = 1  # el primer byte es la marca de borrado
    use_offset: int | None = None
    use_length = 0
    position = 32
    while True:
        if position >= len(data):
            raise SigpacFormatError(ine_code, "RECINTO.dbf con descriptores sin terminar")
        if data[position] == 0x0D:
            break
        descriptor = data[position : position + 32]
        if len(descriptor) < 32:
            raise SigpacFormatError(ine_code, "RECINTO.dbf con descriptores sin terminar")
        name = descriptor[:11].split(b"\x00", 1)[0].decode("latin-1").strip()
        length = descriptor[16]
        if name == USE_FIELD:
            use_offset, use_length = offset_in_record, length
        offset_in_record += length
        position += 32
    if use_offset is None:
        raise SigpacFormatError(ine_code, f"RECINTO.dbf no tiene el campo {USE_FIELD}")
    if offset_in_record != record_length:
        raise SigpacFormatError(ine_code, "RECINTO.dbf con longitud de registro incoherente")
    if header_length + num_records * record_length > len(data):
        raise SigpacFormatError(ine_code, "RECINTO.dbf truncado")
    records: list[tuple[bool, str]] = []
    for index in range(num_records):
        start = header_length + index * record_length
        deleted = data[start] == 0x2A  # «*»
        raw = data[start + use_offset : start + use_offset + use_length]
        records.append((deleted, raw.decode("latin-1").strip()))
    return records


def read_recinto_zip(content: bytes, ine_code: str) -> tuple[RawRecord, ...]:
    """Registros del ZIP en orden de fichero (1..n). Falla con `SigpacFormatError`."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as error:
        raise SigpacFormatError(ine_code, "la descarga no es un ZIP") from error
    with archive:
        members = locate_members(archive, ine_code)
        check_prj(archive.read(members["recinto.prj"]).decode("latin-1"), ine_code)
        shapes = _read_shp(archive.read(members["recinto.shp"]), ine_code)
        uses = _read_dbf_uses(archive.read(members["recinto.dbf"]), ine_code)
    if len(shapes) != len(uses):
        raise SigpacFormatError(
            ine_code,
            f"RECINTO.shp tiene {len(shapes)} registros y RECINTO.dbf {len(uses)}",
        )
    return tuple(
        RawRecord(record_number=i + 1, deleted=deleted, use_code=use, rings=shape)
        for i, (shape, (deleted, use)) in enumerate(zip(shapes, uses, strict=True))
    )

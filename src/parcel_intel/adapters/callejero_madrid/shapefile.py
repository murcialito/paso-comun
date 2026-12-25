"""Lectura del ZIP `Callejero_CM.zip` (Shapefile `GDIE_G_CALLES`) con la biblioteca estándar
(historia #624, ADR 0114). Copiado del patrón de `adapters/sigpac/shapefile.py` (no se
importa: ningún adapter importa de otro).

- SHP: solo PolyLine (tipo 3) en la cabecera y en cada registro; una forma nula o cualquier
  otro tipo es error. Las partes de menos de 2 puntos se ignoran. Toda caja de registro debe
  caer dentro de la Comunidad en EPSG:25830 (cordura frente a un cambio de CRS no declarado).
- DBF en **CP850** (DOS; el byte 29 de la cabecera del fichero real vale 0x02): lista blanca
  estricta. Solo se calculan los desplazamientos de `CDMUNICIPI`, `CDVIAL`, `CDTVIA` y
  `DSVIAL`; ningún otro campo se descodifica. Los registros borrados se saltan y se cuentan.
- Solo se construye la geometría de los registros de los municipios pedidos.

Ningún mensaje de error repite un valor del DBF.
"""

import io
import struct
import zipfile
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from parcel_intel.domain.street_directory import CDVIAL_RE
from parcel_intel.ports.errors import StreetDirectoryFormatError

MAX_MEMBER_BYTES = 500 * 1024 * 1024
"""Un miembro del ZIP que descomprimido pase de esto se rechaza."""

DBF_ENCODING = "cp850"
FIELDS = ("CDMUNICIPI", "CDVIAL", "CDTVIA", "DSVIAL")
"""Lista blanca del DBF: lo único que se lee."""

MIN_X, MAX_X = 300_000.0, 600_000.0
MIN_Y, MAX_Y = 4_350_000.0, 4_600_000.0
"""Cordura de coordenadas en EPSG:25830 (la Comunidad de Madrid con holgura)."""

_SHP = "gdie_g_calles.shp"
_DBF = "gdie_g_calles.dbf"
_PRJ = "gdie_g_calles.prj"
_SHP_FILE_CODE = 9994
_POLYLINE = 3

RawLine = tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class RawStreet:
    """Un registro del Shapefile de un municipio pedido, reducido a la lista blanca."""

    record_number: int
    cdvial: str
    type_code: str
    name: str
    ine_code: str
    parts: tuple[RawLine, ...]


@dataclass(frozen=True)
class RawStreetDirectory:
    streets: tuple[RawStreet, ...]
    deleted_records: int
    omitted_by_ine: tuple[tuple[str, int], ...] = ()
    """Registros omitidos por municipio por tener un CDVIAL de forma inesperada (#997)."""


def _basename(name: str) -> str:
    return name.rsplit("/", 1)[-1].lower()


def locate_members(archive: zipfile.ZipFile) -> dict[str, zipfile.ZipInfo]:
    """`.shp` y `.dbf` obligatorios y únicos; `.prj` opcional (si viene, único). Por nombre
    base sin distinguir mayúsculas; los demás miembros se ignoran."""
    located: dict[str, zipfile.ZipInfo] = {}
    for wanted in (_SHP, _DBF, _PRJ):
        hits = [info for info in archive.infolist() if _basename(info.filename) == wanted]
        if wanted == _PRJ and not hits:
            continue
        if len(hits) != 1:
            raise StreetDirectoryFormatError(
                f"el ZIP no trae exactamente un {wanted.upper()} ({len(hits)})"
            )
        if hits[0].file_size > MAX_MEMBER_BYTES:
            raise StreetDirectoryFormatError(
                f"{wanted.upper()} pasa de {MAX_MEMBER_BYTES} bytes descomprimido"
            )
        located[wanted] = hits[0]
    return located


def check_callejero_zip(content: bytes) -> None:
    """`validate` de la caché: un ZIP truncado o un HTML de error nunca se cachea."""
    if not zipfile.is_zipfile(io.BytesIO(content)):
        raise StreetDirectoryFormatError("la descarga no es un ZIP")
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        locate_members(archive)


def check_prj(text: str) -> None:
    """Solo ETRS89 / UTM huso 30 N (EPSG:25830), como el `.prj` real grabado en
    `tests/fixtures/callejero_madrid/gdie_g_calles.prj`."""
    normalized = "".join(text.split())
    required = (
        'PARAMETER["False_Easting",500000.0]',
        'PARAMETER["False_Northing",0.0]',
        'PARAMETER["Central_Meridian",-3.0]',
        'PARAMETER["Scale_Factor",0.9996]',
        'PARAMETER["Latitude_Of_Origin",0.0]',
        'PROJECTION["Transverse_Mercator"]',
        'UNIT["Meter",1.0]',
    )
    if not (
        normalized.startswith("PROJCS[")
        and ("D_ETRS_1989" in normalized or '"ETRS89"' in normalized)
        and all(item in normalized for item in required)
    ):
        raise StreetDirectoryFormatError("el .prj no es ETRS89 / UTM huso 30N (EPSG:25830)")


def _in_range(x: float, y: float) -> bool:
    return MIN_X <= x <= MAX_X and MIN_Y <= y <= MAX_Y


def _shp_records(data: bytes) -> list[tuple[int, int]]:
    """`(inicio, fin)` del contenido de cada registro. Comprueba tipos y cajas."""
    if len(data) < 100:
        raise StreetDirectoryFormatError("GDIE_G_CALLES.shp sin cabecera")
    (file_code,) = struct.unpack_from(">i", data, 0)
    (shape_type,) = struct.unpack_from("<i", data, 32)
    if file_code != _SHP_FILE_CODE:
        raise StreetDirectoryFormatError("GDIE_G_CALLES.shp no es un Shapefile")
    if shape_type != _POLYLINE:
        raise StreetDirectoryFormatError("geometría no PolyLine en la cabecera del .shp")
    records: list[tuple[int, int]] = []
    offset = 100
    while offset < len(data):
        if offset + 8 > len(data):
            raise StreetDirectoryFormatError("GDIE_G_CALLES.shp truncado")
        _, content_words = struct.unpack_from(">ii", data, offset)
        start = offset + 8
        end = start + 2 * content_words
        if end > len(data) or content_words < 2:
            raise StreetDirectoryFormatError("GDIE_G_CALLES.shp truncado")
        (record_type,) = struct.unpack_from("<i", data, start)
        if record_type != _POLYLINE:
            raise StreetDirectoryFormatError(
                f"geometría no PolyLine en el registro {len(records) + 1}"
            )
        if start + 44 > end:
            raise StreetDirectoryFormatError("registro de PolyLine truncado")
        xmin, ymin, xmax, ymax = struct.unpack_from("<4d", data, start + 4)
        if not (_in_range(xmin, ymin) and _in_range(xmax, ymax)):
            raise StreetDirectoryFormatError(
                f"coordenadas fuera de la Comunidad en EPSG:25830 en el registro {len(records) + 1}"
            )
        records.append((start, end))
        offset = end
    return records


def _read_polyline(data: bytes, start: int, end: int, record_number: int) -> tuple[RawLine, ...]:
    num_parts, num_points = struct.unpack_from("<ii", data, start + 36)
    parts_at = start + 44
    points_at = parts_at + 4 * num_parts
    if num_parts < 0 or num_points < 0 or points_at + 16 * num_points > end:
        raise StreetDirectoryFormatError(f"registro de PolyLine {record_number} truncado")
    starts = list(struct.unpack_from(f"<{num_parts}i", data, parts_at))
    coords = struct.unpack_from(f"<{2 * num_points}d", data, points_at)
    points = [(coords[2 * i], coords[2 * i + 1]) for i in range(num_points)]
    if not all(_in_range(x, y) for x, y in points):
        raise StreetDirectoryFormatError(
            f"coordenadas fuera de la Comunidad en EPSG:25830 en el registro {record_number}"
        )
    bounds = [*starts, num_points]
    if any(a < 0 or a > b for a, b in zip(bounds, bounds[1:], strict=False)):
        raise StreetDirectoryFormatError(
            f"índices de partes no válidos en el registro {record_number}"
        )
    return tuple(tuple(points[a:b]) for a, b in zip(bounds, bounds[1:], strict=False) if b - a >= 2)


@dataclass(frozen=True)
class _DbfLayout:
    num_records: int
    header_length: int
    record_length: int
    fields: dict[str, tuple[int, int]]


def _dbf_layout(data: bytes) -> _DbfLayout:
    if len(data) < 32:
        raise StreetDirectoryFormatError("gdie_g_calles.dbf sin cabecera")
    num_records, header_length, record_length = struct.unpack_from("<IHH", data, 4)
    offset_in_record = 1  # el primer byte es la marca de borrado
    fields: dict[str, tuple[int, int]] = {}
    position = 32
    while True:
        if position >= len(data):
            raise StreetDirectoryFormatError("gdie_g_calles.dbf con descriptores sin terminar")
        if data[position] == 0x0D:
            break
        descriptor = data[position : position + 32]
        if len(descriptor) < 32:
            raise StreetDirectoryFormatError("gdie_g_calles.dbf con descriptores sin terminar")
        name = descriptor[:11].split(b"\x00", 1)[0].decode("ascii", "replace").strip()
        length = descriptor[16]
        if name in FIELDS:
            fields[name] = (offset_in_record, length)
        offset_in_record += length
        position += 32
    missing = [name for name in FIELDS if name not in fields]
    if missing:
        raise StreetDirectoryFormatError(
            f"gdie_g_calles.dbf no tiene el campo {', '.join(missing)}"
        )
    if offset_in_record != record_length:
        raise StreetDirectoryFormatError("gdie_g_calles.dbf con longitud de registro incoherente")
    if header_length + num_records * record_length > len(data):
        raise StreetDirectoryFormatError("gdie_g_calles.dbf truncado")
    return _DbfLayout(num_records, header_length, record_length, fields)


def _field(data: bytes, record_start: int, layout: _DbfLayout, name: str) -> str:
    offset, length = layout.fields[name]
    raw = data[record_start + offset : record_start + offset + length]
    return raw.decode(DBF_ENCODING).strip()


def read_callejero_zip(content: bytes, ine_codes: Sequence[str]) -> RawStreetDirectory:
    """Viales de los municipios pedidos (INE de 5 dígitos) en orden de fichero."""
    wanted = {code[2:]: code for code in ine_codes}
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as error:
        raise StreetDirectoryFormatError("la descarga no es un ZIP") from error
    with archive:
        members = locate_members(archive)
        if _PRJ in members:
            check_prj(archive.read(members[_PRJ]).decode("latin-1"))
        shp = archive.read(members[_SHP])
        dbf = archive.read(members[_DBF])
    records = _shp_records(shp)
    layout = _dbf_layout(dbf)
    if len(records) != layout.num_records:
        raise StreetDirectoryFormatError(
            f"GDIE_G_CALLES.shp tiene {len(records)} registros y gdie_g_calles.dbf "
            f"{layout.num_records}"
        )
    streets: list[RawStreet] = []
    deleted = 0
    omitted: Counter[str] = Counter()
    for index, (start, end) in enumerate(records):
        record_number = index + 1
        record_start = layout.header_length + index * layout.record_length
        if dbf[record_start] == 0x2A:  # «*»: registro borrado
            deleted += 1
            continue
        municipality = _field(dbf, record_start, layout, "CDMUNICIPI")
        if len(municipality) != 3 or not municipality.isdigit():
            raise StreetDirectoryFormatError(
                f"CDMUNICIPI sin la forma de 3 dígitos en el registro {record_number}"
            )
        if municipality not in wanted:
            continue
        cdvial = _field(dbf, record_start, layout, "CDVIAL")
        if not CDVIAL_RE.match(cdvial):
            omitted[wanted[municipality]] += 1  # registro omitido, se cuenta (#997)
            continue
        parts = _read_polyline(shp, start, end, record_number)
        if not parts:
            raise StreetDirectoryFormatError(
                f"el registro {record_number} no tiene ninguna parte con 2 puntos"
            )
        streets.append(
            RawStreet(
                record_number=record_number,
                cdvial=cdvial,
                type_code=_field(dbf, record_start, layout, "CDTVIA"),
                name=_field(dbf, record_start, layout, "DSVIAL"),
                ine_code=wanted[municipality],
                parts=parts,
            )
        )
    return RawStreetDirectory(
        streets=tuple(streets),
        deleted_records=deleted,
        omitted_by_ine=tuple(sorted(omitted.items())),
    )

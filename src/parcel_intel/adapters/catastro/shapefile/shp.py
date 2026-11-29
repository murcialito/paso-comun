"""Lector `.shp` con la librería estándar (historia #299, ADR 0073).

Cabecera de 100 bytes (código 9994 big-endian, tipo de forma little-endian en el byte 32, bbox en
36-67). Registros: cabecera big-endian (número, longitud en palabras de 16 bits) y contenido
little-endian. Solo se parsean los tipos 0 (nulo), 3/13/23 (línea) y 5/15/25 (polígono); Z y M se
saltan por la longitud del registro. Una capa que no se parsea solo lee la cabecera.
"""

import struct
from dataclasses import dataclass

from parcel_intel.domain.geometry import BBox
from parcel_intel.ports.errors import ShapefileFormatError

_FILE_CODE = 9994
NULL = 0
LINE_TYPES = frozenset({3, 13, 23})
POLYGON_TYPES = frozenset({5, 15, 25})

_SHAPE_NAMES = {
    0: "nulo",
    1: "punto",
    3: "línea",
    5: "polígono",
    8: "multipunto",
    11: "punto",
    13: "línea",
    15: "polígono",
    18: "multipunto",
    21: "punto",
    23: "línea",
    25: "polígono",
    28: "multipunto",
}

Part = tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class ShpHeader:
    shape_type: int
    bbox: BBox

    @property
    def shape_name(self) -> str:
        return _SHAPE_NAMES.get(self.shape_type, f"tipo {self.shape_type}")


def read_shp_header(data: bytes, label: str) -> ShpHeader:
    if len(data) < 100:
        raise ShapefileFormatError(f"{label}: .shp sin cabecera")
    (file_code,) = struct.unpack_from(">i", data, 0)
    if file_code != _FILE_CODE:
        raise ShapefileFormatError(f"{label}: el .shp no es un Shapefile")
    (shape_type,) = struct.unpack_from("<i", data, 32)
    minx, miny, maxx, maxy = struct.unpack_from("<4d", data, 36)
    return ShpHeader(shape_type, (minx, miny, maxx, maxy))


def _records(data: bytes, label: str) -> list[tuple[int, int, int]]:
    """`(tipo, inicio, fin)` del contenido de cada registro."""
    found: list[tuple[int, int, int]] = []
    offset = 100
    while offset < len(data):
        if offset + 8 > len(data):
            raise ShapefileFormatError(f"{label}: .shp truncado (registro {len(found) + 1})")
        _, words = struct.unpack_from(">ii", data, offset)
        start = offset + 8
        end = start + 2 * words
        if words < 2 or end > len(data):
            raise ShapefileFormatError(f"{label}: .shp truncado (registro {len(found) + 1})")
        (record_type,) = struct.unpack_from("<i", data, start)
        found.append((record_type, start, end))
        offset = end
    return found


def count_shp_records(data: bytes, label: str) -> int:
    """Número de registros recorriendo solo sus cabeceras."""
    read_shp_header(data, label)
    return len(_records(data, label))


def _parts(data: bytes, start: int, end: int, label: str, position: int) -> tuple[Part, ...]:
    if start + 44 > end:
        raise ShapefileFormatError(f"{label}: registro {position} truncado")
    num_parts, num_points = struct.unpack_from("<ii", data, start + 36)
    parts_at = start + 44
    points_at = parts_at + 4 * num_parts
    if num_parts < 0 or num_points < 0 or points_at + 16 * num_points > end:
        raise ShapefileFormatError(f"{label}: registro {position} truncado")
    starts = list(struct.unpack_from(f"<{num_parts}i", data, parts_at))
    coords = struct.unpack_from(f"<{2 * num_points}d", data, points_at)
    points = [(coords[2 * i], coords[2 * i + 1]) for i in range(num_points)]
    bounds = [*starts, num_points]
    if any(a < 0 or a > b for a, b in zip(bounds, bounds[1:], strict=False)):
        raise ShapefileFormatError(
            f"{label}: índices de partes no válidos en el registro {position}"
        )
    return tuple(tuple(points[a:b]) for a, b in zip(bounds, bounds[1:], strict=False) if b > a)


def read_shapes(data: bytes, label: str, allowed: frozenset[int]) -> list[tuple[Part, ...] | None]:
    """Partes de cada registro (anillos de un polígono o líneas de una polilínea), `None` para
    una forma nula. Un tipo fuera de `allowed` → `ShapefileFormatError`."""
    header = read_shp_header(data, label)
    if header.shape_type not in allowed | {NULL}:
        raise ShapefileFormatError(f"{label}: tipo de forma {header.shape_name} no esperado")
    shapes: list[tuple[Part, ...] | None] = []
    for position, (record_type, start, end) in enumerate(_records(data, label), start=1):
        if record_type == NULL:
            shapes.append(None)
        elif record_type in allowed:
            shapes.append(_parts(data, start, end, label, position))
        else:
            raise ShapefileFormatError(
                f"{label}: tipo de forma no esperado en el registro {position}"
            )
    return shapes

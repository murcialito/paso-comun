"""Punto de marcador de un caso en el mapa del backoffice (historia #760, ADR 0134 §2).

El índice de paquetes (candidatos e indicios) lleva por entrada `centro = [lon, lat]`: el punto a
mitad de longitud del tramo. Solo sitúa un marcador en la vista de mapa del municipio; no es una
medida, no entra en ninguna huella ni cambia ningún id. Solo stdlib, módulo hoja.
"""

import math
from collections.abc import Sequence
from typing import Final

MARKER_DECIMALS: Final = 5
"""Decimales del centro en WGS84 (≈1 m)."""

Point = Sequence[float]
Line = Sequence[Point]
Polygon = Sequence[Line]


def _scale(lines: Sequence[Line], lonlat: bool) -> float:
    """Factor de la x en la medida: `cos(latitud media)` en grados, 1 en metros."""
    if not lonlat:
        return 1.0
    lats = [float(p[1]) for line in lines for p in line]
    return math.cos(math.radians(sum(lats) / len(lats))) if lats else 1.0


def _length(a: Point, b: Point, kx: float) -> float:
    return math.hypot((float(b[0]) - float(a[0])) * kx, float(b[1]) - float(a[1]))


def _round(point: tuple[float, float], lonlat: bool) -> tuple[float, float]:
    if not lonlat:
        return point
    return (round(point[0], MARKER_DECIMALS), round(point[1], MARKER_DECIMALS))


def _finite(point: tuple[float, float]) -> bool:
    return math.isfinite(point[0]) and math.isfinite(point[1])


def marker_point(
    lines: Sequence[Line],
    polygons: Sequence[Polygon] = (),
    *,
    lonlat: bool,
) -> tuple[float, float] | None:
    """Punto a mitad de longitud del conjunto de líneas (recorridas en orden); sin líneas, el
    centro del cuadro de los anillos exteriores; sin nada medible, None. Con lonlat=True la
    longitud se mide en equirrectangular local (dx · cos(latitud media)): solo sitúa un marcador,
    no es una medida. Redondeo a MARKER_DECIMALS solo con lonlat=True."""
    usable = [line for line in lines if len(line) >= 2]
    kx = _scale(usable, lonlat)
    total = sum(_length(a, b, kx) for line in usable for a, b in zip(line, line[1:], strict=False))
    if total > 0 and math.isfinite(total):
        half = total / 2
        walked = 0.0
        for line in usable:
            for a, b in zip(line, line[1:], strict=False):
                step = _length(a, b, kx)
                if step > 0 and walked + step >= half:
                    t = (half - walked) / step
                    point = (
                        float(a[0]) + (float(b[0]) - float(a[0])) * t,
                        float(a[1]) + (float(b[1]) - float(a[1])) * t,
                    )
                    return _round(point, lonlat) if _finite(point) else None
                walked += step
    rings = [polygon[0] for polygon in polygons if polygon and polygon[0]]
    xs = [float(p[0]) for ring in rings for p in ring]
    ys = [float(p[1]) for ring in rings for p in ring]
    if not xs:
        return None
    point = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
    return _round(point, lonlat) if _finite(point) else None


def marker_problems(value: object, path: str) -> list[str]:
    """Problemas de un `centro` ya serializado: dos números finitos dentro de
    [-180, 180] × [-90, 90]. Mensajes sin el valor."""
    if (
        not isinstance(value, list)
        or len(value) != 2
        or not all(isinstance(n, int | float) and not isinstance(n, bool) for n in value)
    ):
        return [f"{path}: debe ser [lon, lat]"]
    lon, lat = float(value[0]), float(value[1])
    if not (math.isfinite(lon) and math.isfinite(lat)) or abs(lon) > 180 or abs(lat) > 90:
        return [f"{path}: fuera de rango"]
    return []

"""Metros de cada línea dentro de cada zona, con lo solapado para la primera (historia #415).

Implementa `LineZoneCoverPort` con shapely (ADR 0032). Cada zona se construye una sola vez
(`unary_union` de `make_valid(Polygon(anillo))`, solo partes de área). Por línea se va
restando de lo que queda cada zona ya contada: restar la zona de lo que queda (y no la línea
ya asignada) es robusto ante el ruido de coma flotante. Sin red ni E/S.
"""

from collections.abc import Sequence

import shapely
from shapely.geometry import LineString, MultiLineString, MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry

from parcel_intel.domain.geometry import Geometry, Line

_METRIC_SRID = 25830


def _area_parts(shape: BaseGeometry) -> list[Polygon]:
    if shape.is_empty:
        return []
    if isinstance(shape, Polygon):
        return [shape] if shape.area > 0.0 else []
    if isinstance(shape, MultiPolygon):
        return [part for part in shape.geoms if part.area > 0.0]
    return [poly for part in getattr(shape, "geoms", ()) for poly in _area_parts(part)]


def _zone_shape(zone: Geometry) -> BaseGeometry:
    polygons: list[Polygon] = []
    for ring in zone.rings:
        if len(ring) < 4:
            continue
        polygon = Polygon(ring)
        polygons.extend(_area_parts(polygon if polygon.is_valid else shapely.make_valid(polygon)))
    return shapely.unary_union(polygons) if polygons else MultiPolygon()


def _linear_length(shape: BaseGeometry) -> float:
    """Longitud de las partes de dimensión 1 (los puntos de contacto no cuentan)."""
    if shape.is_empty:
        return 0.0
    if isinstance(shape, LineString | MultiLineString):
        return float(shape.length)
    return sum(_linear_length(part) for part in getattr(shape, "geoms", ()))


def _bboxes_touch(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


class ShapelyLineZoneCover:
    """Implementa `LineZoneCoverPort`."""

    def lengths_inside(
        self, lines: Sequence[Line], zones: Sequence[Geometry]
    ) -> tuple[tuple[float, ...], ...]:
        for zone in zones:
            if zone.srid != _METRIC_SRID:
                raise ValueError(f"zona en EPSG:{zone.srid}, se esperaba {_METRIC_SRID}")
        shapes = [_zone_shape(zone) for zone in zones]
        bounds = [tuple(shape.bounds) if not shape.is_empty else None for shape in shapes]
        result: list[tuple[float, ...]] = []
        for line in lines:
            row = [0.0] * len(shapes)
            if len(line) >= 2 and LineString(line).length > 0.0:
                remaining: BaseGeometry = LineString(line)
                for i, shape in enumerate(shapes):
                    zone_bounds = bounds[i]
                    if remaining.is_empty or zone_bounds is None:
                        continue
                    if not _bboxes_touch(tuple(remaining.bounds), zone_bounds):
                        continue
                    row[i] = _linear_length(remaining.intersection(shape))
                    remaining = remaining.difference(shape)
            result.append(tuple(row))
        return tuple(result)

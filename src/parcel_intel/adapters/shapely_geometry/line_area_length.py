"""Metros de unas líneas dentro de unas zonas con huecos (historia #403, ADR 0124).

Implementa `LineAreaLengthPort` con shapely (ADR 0032). Cada zona es la unión de sus partes
(`Polygon(exterior, huecos)`), así que lo que va dentro de un hueco no cuenta; la unión de
todas las zonas cuenta una vez la frontera común de dos zonas que se tocan. Criba por caja y
geometrías preparadas antes de intersecar. Solo cuentan las partes de dimensión 1. Sin red ni
E/S.
"""

from collections.abc import Sequence

import shapely
from shapely.geometry import LineString, MultiLineString, Polygon
from shapely.geometry.base import BaseGeometry

from parcel_intel.domain.geometry import MultiLineGeometry, PolygonPart
from parcel_intel.domain.indicio_planning_context import LineAreaLengths

_METRIC_SRID = 25830


def _linear_length(shape: BaseGeometry) -> float:
    """Longitud de las partes de dimensión 1 (los puntos de contacto no cuentan)."""
    if shape.is_empty:
        return 0.0
    if isinstance(shape, LineString | MultiLineString):
        return float(shape.length)
    return sum(_linear_length(part) for part in getattr(shape, "geoms", ()))


def _line_shape(line: MultiLineGeometry) -> BaseGeometry | None:
    parts = [LineString(part) for part in line.lines if len(part) >= 2]
    parts = [part for part in parts if part.length > 0.0]
    if not parts:
        return None
    return MultiLineString(parts) if len(parts) > 1 else parts[0]


def _zone_shape(parts: tuple[PolygonPart, ...]) -> BaseGeometry:
    polygons = [Polygon(part.exterior, list(part.holes)) for part in parts]
    return shapely.unary_union([shapely.make_valid(p) for p in polygons])


def _boxes_touch(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    return not (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1])


def _inside(line: BaseGeometry, zone: BaseGeometry) -> float:
    if zone.is_empty or not _boxes_touch(line.bounds, zone.bounds):
        return 0.0
    if not zone.intersects(line):  # `zone` va preparada
        return 0.0
    return _linear_length(line.intersection(zone))


class ShapelyLineAreaLength:
    """Implementa `LineAreaLengthPort`."""

    def lengths_inside(
        self,
        lines: Sequence[MultiLineGeometry],
        zones: Sequence[tuple[PolygonPart, ...]],
        srid: int,
    ) -> tuple[LineAreaLengths, ...]:
        if srid != _METRIC_SRID:
            raise ValueError(f"se esperaba EPSG:{_METRIC_SRID}")
        for line in lines:
            if line.srid != srid:
                raise ValueError(f"línea en EPSG:{line.srid}, se esperaba {srid}")
        if not zones:
            return tuple(LineAreaLengths(per_zone=(), union=0.0) for _ in lines)
        shapes = [_zone_shape(parts) for parts in zones]
        union = shapely.unary_union(shapes)
        for shape in (*shapes, union):
            shapely.prepare(shape)
        found: list[LineAreaLengths] = []
        for line in lines:
            subject = _line_shape(line)
            if subject is None:
                found.append(LineAreaLengths(per_zone=tuple(0.0 for _ in shapes), union=0.0))
                continue
            found.append(
                LineAreaLengths(
                    per_zone=tuple(_inside(subject, shape) for shape in shapes),
                    union=_inside(subject, union),
                )
            )
        return tuple(found)

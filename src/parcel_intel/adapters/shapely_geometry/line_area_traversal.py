"""Banda y cruce de unas líneas respecto a unas zonas (historia #1021, ADR 0170).

Implementa `LineAreaTraversalPort` con shapely (ADR 0032). Por municipio: `U` es la unión de las
zonas y `B = U.buffer(band_m)` (parámetros por defecto de shapely). Por línea, `band_m` son los
metros de dimensión 1 de `línea ∩ B`, y `crosses` exige las tres a la vez: (a) la línea tiene
metros dentro de `U` (tocar en un punto no vale), (b) ningún extremo de ninguna de sus partes toca
`U` (ni dentro ni en el borde) y (c) `línea − U` tiene al menos dos trozos con longitud. Un roce de
esquina (entra y sale por el mismo lado) cuenta como cruce. Sin red ni E/S.
"""

from collections.abc import Sequence

import shapely
from shapely.geometry import LineString, MultiLineString, Point
from shapely.geometry.base import BaseGeometry

from parcel_intel.adapters.shapely_geometry.line_area_length import (
    _line_shape,
    _linear_length,
    _zone_shape,
)
from parcel_intel.domain.geometry import MultiLineGeometry, PolygonPart
from parcel_intel.domain.line_area_traversal import LineAreaTraversal

_METRIC_SRID = 25830


def _endpoints(line: BaseGeometry) -> list[Point]:
    parts = line.geoms if isinstance(line, MultiLineString) else [line]
    points: list[Point] = []
    for part in parts:
        if isinstance(part, LineString) and not part.is_empty:
            points.append(Point(part.coords[0]))
            points.append(Point(part.coords[-1]))
    return points


def _pieces_with_length(shape: BaseGeometry) -> int:
    if shape.is_empty:
        return 0
    if isinstance(shape, LineString):
        return 1 if shape.length > 0.0 else 0
    return sum(_pieces_with_length(part) for part in getattr(shape, "geoms", ()))


def _crosses(line: BaseGeometry, union: BaseGeometry) -> bool:
    if not union.intersects(line):
        return False
    if _linear_length(line.intersection(union)) <= 0.0:
        return False
    if any(union.intersects(point) for point in _endpoints(line)):
        return False
    return _pieces_with_length(line.difference(union)) >= 2


class ShapelyLineAreaTraversal:
    """Implementa `LineAreaTraversalPort`."""

    def traversals(
        self,
        lines: Sequence[MultiLineGeometry],
        zones: Sequence[tuple[PolygonPart, ...]],
        band_m: float,
        srid: int,
    ) -> tuple[LineAreaTraversal, ...]:
        if srid != _METRIC_SRID:
            raise ValueError(f"se esperaba EPSG:{_METRIC_SRID}")
        if band_m < 0.0:
            raise ValueError("banda negativa")
        for line in lines:
            if line.srid != srid:
                raise ValueError(f"línea en EPSG:{line.srid}, se esperaba {srid}")
        if not zones:
            return tuple(LineAreaTraversal(band_m=0.0, crosses=False) for _ in lines)
        union = shapely.unary_union([_zone_shape(parts) for parts in zones])
        band = union.buffer(band_m)
        shapely.prepare(union)
        shapely.prepare(band)
        found: list[LineAreaTraversal] = []
        for line in lines:
            subject = _line_shape(line)
            if subject is None or union.is_empty:
                found.append(LineAreaTraversal(band_m=0.0, crosses=False))
                continue
            inside_band = (
                _linear_length(subject.intersection(band)) if band.intersects(subject) else 0.0
            )
            found.append(LineAreaTraversal(band_m=inside_band, crosses=_crosses(subject, union)))
        return tuple(found)

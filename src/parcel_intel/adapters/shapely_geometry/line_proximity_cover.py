"""Metros de unas líneas a <= d de cada línea objetivo y de su unión (historia #625, ADR 0117).

Implementa `LineProximityCoverPort` con shapely (ADR 0032). La zona de cada objetivo es
`MultiLineString(partes).buffer(d, quad_segs=8)` y se usa sin salir de shapely: así conserva
los huecos (la zona de 10 m de un vial en anillo no rellena el interior del anillo, CA7 e).
Solo cuentan las partes de dimensión 1 de la intersección. Sin red ni E/S.
"""

from collections.abc import Sequence

import shapely
from shapely.geometry import LineString, MultiLineString
from shapely.geometry.base import BaseGeometry

from parcel_intel.domain.geometry import Line, MultiLineGeometry
from parcel_intel.domain.street_directory_citation import LineProximity

_METRIC_SRID = 25830
_QUAD_SEGS = 8


def _linear_length(shape: BaseGeometry) -> float:
    """Longitud de las partes de dimensión 1 (los puntos de contacto no cuentan)."""
    if shape.is_empty:
        return 0.0
    if isinstance(shape, LineString | MultiLineString):
        return float(shape.length)
    return sum(_linear_length(part) for part in getattr(shape, "geoms", ()))


def _measurable(lines: Sequence[Line]) -> list[LineString]:
    found: list[LineString] = []
    for line in lines:
        if len(line) < 2:
            continue
        shape = LineString(line)
        if shape.length > 0.0:
            found.append(shape)
    return found


class ShapelyLineProximityCover:
    """Implementa `LineProximityCoverPort`."""

    def lengths_near(
        self, lines: Sequence[Line], targets: Sequence[MultiLineGeometry], distance_m: float
    ) -> LineProximity:
        if not distance_m > 0.0:
            raise ValueError("la distancia debe ser positiva")
        for target in targets:
            if target.srid != _METRIC_SRID:
                raise ValueError(f"objetivo en EPSG:{target.srid}, se esperaba {_METRIC_SRID}")
        if not targets:
            return LineProximity(per_target=(), any_target=0.0)
        subject = _measurable(lines)
        zones: list[BaseGeometry] = []
        for target in targets:
            parts = _measurable(target.lines)
            zones.append(
                MultiLineString(parts).buffer(distance_m, quad_segs=_QUAD_SEGS)
                if parts
                else shapely.Polygon()
            )
        if not subject:
            return LineProximity(per_target=tuple(0.0 for _ in targets), any_target=0.0)
        shape = MultiLineString(subject) if len(subject) > 1 else subject[0]
        per_target = tuple(
            _linear_length(shape.intersection(zone)) if not zone.is_empty else 0.0 for zone in zones
        )
        union = shapely.unary_union([zone for zone in zones if not zone.is_empty])
        any_target = _linear_length(shape.intersection(union)) if not union.is_empty else 0.0
        return LineProximity(per_target=per_target, any_target=any_target)

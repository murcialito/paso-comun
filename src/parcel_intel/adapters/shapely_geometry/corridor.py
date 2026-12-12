import logging
from collections.abc import Sequence

import shapely
from shapely.geometry import LineString, MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from parcel_intel.adapters.shapely_geometry.clipping import _normalized_ring, _polygons
from parcel_intel.domain.geometry import Geometry, Line, PolygonPart

_LOG = logging.getLogger(__name__)


class ShapelyCorridorSubtractor:
    """Implementa `CorridorSubtractionPort` con `shapely` (historia #772, ADR 0136): resta a la
    superficie la unión de `buffer(línea, d, extremos planos)`, con uniones redondeadas. Un
    sujeto inválido se repara con `make_valid`. Si ningún pasillo se solapa con la superficie
    (área de la intersección 0), devuelve sus anillos tal cual."""

    def subtract_corridors(
        self, surface: Geometry, lines: Sequence[Line], half_width_m: float
    ) -> tuple[PolygonPart, ...]:
        if half_width_m <= 0:
            raise ValueError("el semiancho debe ser positivo")
        rings = tuple(ring for ring in surface.rings if len(ring) >= 4)
        if not rings:
            return ()
        shape: BaseGeometry = MultiPolygon([Polygon(ring) for ring in rings])
        if not shape.is_valid:
            _LOG.warning("geometría inválida; se repara con make_valid antes de restar")
            shape = shapely.make_valid(shape)
        buffers = [
            LineString(line).buffer(half_width_m, cap_style="flat", join_style="round")
            for line in lines
            if len(line) >= 2
        ]
        if not buffers:
            return tuple(PolygonPart(ring) for ring in rings)
        corridor = unary_union(buffers)
        if shape.intersection(corridor).area <= 0:
            return tuple(PolygonPart(ring) for ring in rings)
        result = shape.difference(corridor)
        parts: list[PolygonPart] = []
        for polygon in _polygons(result):
            oriented = orient(polygon, 1.0)
            exterior = _normalized_ring(list(oriented.exterior.coords))
            holes = sorted(_normalized_ring(list(i.coords)) for i in oriented.interiors)
            parts.append(PolygonPart(exterior=exterior, holes=tuple(holes)))
        parts.sort(key=lambda p: p.exterior)
        return tuple(parts)

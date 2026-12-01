"""Esqueleto de Voronoi de una parte de franja (historia #458, ADR 0090).

Implementa `StripSkeletonPort` con `shapely` (ya dependencia, ADR 0032): contorno densificado
cada `step_m`, aristas de Voronoi de esos puntos y solo las que la parte cubre. Extremos
redondeados a 0,01 m y orden canónico para que el dominio sea determinista. Sin red.
"""

import shapely
from shapely.geometry import MultiPoint, Polygon
from shapely.geometry.base import BaseGeometry

from parcel_intel.domain.geometry import Point, Ring
from parcel_intel.domain.strip_axis import Segment
from parcel_intel.ports.errors import StripSkeletonUnavailableError

_DECIMALS = 2
_LINESTRING = int(shapely.GeometryType.LINESTRING)


def _single_polygon(part: Ring) -> Polygon:
    if len(part) < 3:
        raise StripSkeletonUnavailableError
    polygon: BaseGeometry = Polygon(part)
    if not polygon.is_valid:
        polygon = shapely.make_valid(polygon)
        if not isinstance(polygon, Polygon):
            polygons = [
                g for g in getattr(polygon, "geoms", ()) if isinstance(g, Polygon) and g.area > 0
            ]
            if len(polygons) != 1:
                raise StripSkeletonUnavailableError
            polygon = polygons[0]
    if not isinstance(polygon, Polygon) or polygon.is_empty or polygon.area <= 0:
        raise StripSkeletonUnavailableError
    return polygon


def _point(x: float, y: float) -> Point:
    return (round(x, _DECIMALS) + 0.0, round(y, _DECIMALS) + 0.0)


class ShapelyStripSkeleton:
    """Implementa `StripSkeletonPort`."""

    def skeleton(self, part: Ring, step_m: float) -> tuple[Segment, ...]:
        polygon = _single_polygon(part)
        boundary = shapely.segmentize(polygon.exterior, step_m)
        coords = list(boundary.coords)
        if len(coords) > 1 and coords[0] == coords[-1]:
            coords = coords[:-1]
        unique = sorted(set(coords))
        if len(unique) < 3:
            raise StripSkeletonUnavailableError
        edges = shapely.voronoi_polygons(MultiPoint(unique), only_edges=True)
        lines = shapely.get_parts(edges)
        lines = lines[shapely.get_type_id(lines) == _LINESTRING]
        shapely.prepare(polygon)
        inside = lines[shapely.covers(polygon, lines)]
        found: set[Segment] = set()
        for line in inside:
            points = list(line.coords)
            for (x1, y1), (x2, y2) in zip(points, points[1:], strict=False):
                a, b = _point(x1, y1), _point(x2, y2)
                if a == b:
                    continue
                found.add((a, b) if a < b else (b, a))
        return tuple(sorted(found))

import logging
from collections.abc import Sequence

import shapely
from shapely.geometry import LineString, MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.geometry.polygon import orient

from parcel_intel.domain.geometry import (
    Geometry,
    LineGeometry,
    MultiLineGeometry,
    PolygonPart,
    Ring,
)
from parcel_intel.ports.errors import ClippedGeometryHasHolesError

_LOG = logging.getLogger(__name__)


def _to_shapely(geometry: Geometry) -> BaseGeometry:
    polygons = [Polygon(ring) for ring in geometry.rings if len(ring) >= 3]
    shape: BaseGeometry = MultiPolygon(polygons)
    if not shape.is_valid:
        _LOG.warning("geometría inválida; se repara con make_valid antes de recortar")
        shape = shapely.make_valid(shape)
    return shape


def _polygons(shape: BaseGeometry) -> list[Polygon]:
    """Solo las partes de dimensión 2 y de área > 0 (se descartan puntos y líneas)."""
    if isinstance(shape, Polygon):
        return [shape] if shape.area > 0 else []
    if shape.is_empty or not hasattr(shape, "geoms"):
        return []
    found: list[Polygon] = []
    for part in shape.geoms:
        found.extend(_polygons(part))
    return found


def _lines(shape: BaseGeometry) -> list[LineString]:
    """Solo las partes de dimensión 1 y de longitud > 0 (se descartan puntos)."""
    if isinstance(shape, LineString):
        return [shape] if shape.length > 0 else []
    if shape.is_empty or not hasattr(shape, "geoms"):
        return []
    found: list[LineString] = []
    for part in shape.geoms:
        found.extend(_lines(part))
    return found


class ShapelyLineClipper:
    """Implementa `LineClippingPort` con `shapely` (historia #27)."""

    def clip(self, subject: LineGeometry, boundary: Geometry) -> MultiLineGeometry:
        if subject.srid != boundary.srid:
            raise ValueError(f"srid distinto: subject={subject.srid}, boundary={boundary.srid}")
        if len(subject.points) < 2 or not boundary.rings:
            return MultiLineGeometry(lines=(), srid=subject.srid)
        result = LineString(subject.points).intersection(_to_shapely(boundary))
        lines = tuple(tuple((x, y) for x, y in line.coords) for line in _lines(result))
        return MultiLineGeometry(lines=lines, srid=subject.srid)


class ShapelyLineBuffer:
    """Implementa `LineBufferingPort` con `shapely` (historia #250).

    `Geometry` no modela huecos: se conserva solo el contorno exterior de cada parte
    (un cauce que se cierra sobre sí mismo rellena el hueco, lo que solo amplía la franja)."""

    def buffer(self, line: LineGeometry, distance_m: float) -> Geometry:
        if distance_m <= 0:
            raise ValueError("la distancia debe ser positiva")
        if len(line.points) < 2:
            return Geometry(rings=(), srid=line.srid)
        shape = LineString(line.points).buffer(distance_m, quad_segs=8)
        rings = tuple(tuple((x, y) for x, y in p.exterior.coords) for p in _polygons(shape))
        return Geometry(rings=rings, srid=line.srid)


def _normalized_ring(coords: Sequence[tuple[float, ...]]) -> Ring:
    """Anillo cerrado que empieza en su vértice menor (lexicográfico)."""
    points = [(float(c[0]), float(c[1])) for c in coords[:-1]]
    start = points.index(min(points))
    rotated = points[start:] + points[:start]
    return (*rotated, rotated[0])


class ShapelyPolygonPartClipper:
    """Implementa `PolygonPartClippingPort` con `shapely` (historia #494, ADR 0116): recorte
    exacto de polígonos con huecos, exterior antihorario y huecos horarios (RFC 7946) y orden
    determinista. Un sujeto inválido se repara con `make_valid`, como `ShapelyPolygonClipper`."""

    def clip_parts(
        self, subject: tuple[PolygonPart, ...], boundary: Geometry, srid: int
    ) -> tuple[PolygonPart, ...]:
        if boundary.srid != srid:
            raise ValueError(f"srid distinto: subject={srid}, boundary={boundary.srid}")
        if not subject or not boundary.rings:
            return ()
        shape: BaseGeometry = MultiPolygon([Polygon(p.exterior, p.holes) for p in subject])
        if not shape.is_valid:
            _LOG.warning("geometría inválida; se repara con make_valid antes de recortar")
            shape = shapely.make_valid(shape)
        result = shape.intersection(_to_shapely(boundary))
        parts: list[PolygonPart] = []
        for polygon in _polygons(result):
            oriented = orient(polygon, 1.0)
            exterior = _normalized_ring(list(oriented.exterior.coords))
            holes = sorted(_normalized_ring(list(i.coords)) for i in oriented.interiors)
            parts.append(PolygonPart(exterior=exterior, holes=tuple(holes)))
        parts.sort(key=lambda p: p.exterior)
        return tuple(parts)


class ShapelyPolygonClipper:
    """Implementa `PolygonClippingPort` con `shapely` (única librería de
    geometría computacional del proyecto; ADR 0032). Ningún otro módulo la
    importa y el contrato de capas la prohíbe en el dominio."""

    def clip(self, subject: Geometry, boundary: Geometry) -> Geometry:
        if subject.srid != boundary.srid:
            raise ValueError(f"srid distinto: subject={subject.srid}, boundary={boundary.srid}")
        if not subject.rings or not boundary.rings:
            return Geometry(rings=(), srid=subject.srid)
        result = _to_shapely(subject).intersection(_to_shapely(boundary))
        polygons = _polygons(result)
        holes = sum(len(p.interiors) for p in polygons)
        if holes:
            raise ClippedGeometryHasHolesError(holes)
        rings = tuple(tuple((x, y) for x, y in p.exterior.coords) for p in polygons)
        return Geometry(rings=rings, srid=subject.srid)

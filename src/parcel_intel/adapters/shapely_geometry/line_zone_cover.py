"""Metros de cada línea dentro de cada zona, con lo solapado para la primera (historia #415),
y sus intervalos a lo largo de la línea dentro de unas zonas elegidas (historia #706).

Implementa `LineZoneCoverPort` y `LineZoneIntervalsPort` con shapely (ADR 0032). Cada zona se
construye una sola vez
(`unary_union` de `make_valid(Polygon(exterior, huecos))`, solo partes de área). Por línea se va
restando de lo que queda cada zona ya contada: restar la zona de lo que queda (y no la línea
ya asignada) es robusto ante el ruido de coma flotante. Sin red ni E/S.
"""

import math
from collections.abc import Sequence

import shapely
from shapely.geometry import LineString, MultiLineString, MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry

from parcel_intel.domain.geometry import Line, PolygonPart


def _area_parts(shape: BaseGeometry) -> list[Polygon]:
    if shape.is_empty:
        return []
    if isinstance(shape, Polygon):
        return [shape] if shape.area > 0.0 else []
    if isinstance(shape, MultiPolygon):
        return [part for part in shape.geoms if part.area > 0.0]
    return [poly for part in getattr(shape, "geoms", ()) for poly in _area_parts(part)]


def _zone_shape(zone: tuple[PolygonPart, ...]) -> BaseGeometry:
    polygons: list[Polygon] = []
    for part in zone:
        polygon = Polygon(part.exterior, part.holes)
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
        self, lines: Sequence[Line], zones: Sequence[tuple[PolygonPart, ...]]
    ) -> tuple[tuple[float, ...], ...]:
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


_TOUCH_M = 1e-6
"""Dos intervalos a esta distancia o menos se funden (ruido de coma flotante)."""


def _line_parts(shape: BaseGeometry) -> list[LineString]:
    """Partes de dimensión 1 (los puntos de contacto no cuentan)."""
    if shape.is_empty:
        return []
    if isinstance(shape, LineString):
        return [shape] if shape.length > 0.0 else []
    return [line for part in getattr(shape, "geoms", ()) for line in _line_parts(part)]


def _merge(intervals: list[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
    groups: list[list[float]] = []
    for start, end in sorted(intervals):
        if groups and start <= groups[-1][1] + _TOUCH_M:
            groups[-1][1] = max(groups[-1][1], end)
        else:
            groups.append([start, end])
    return tuple((a, b) for a, b in groups if b > a)


class ShapelyLineZoneIntervals:
    """Implementa `LineZoneIntervalsPort`. El área efectiva de cada zona elegida es la zona
    menos cada zona anterior cuya caja toca la suya, **polígono a polígono** y sin unir la capa
    entera (lección de #416: GEOS se rompe con uniones grandes). Cada línea se mide **por
    segmento** (recto): la posición a lo largo no es ambigua aunque la línea se cruce consigo
    misma o sea un anillo."""

    def intervals_inside(
        self,
        lines: Sequence[Line],
        zones: Sequence[tuple[PolygonPart, ...]],
        selected: frozenset[int],
    ) -> tuple[tuple[tuple[float, float], ...], ...]:
        if not selected:
            return tuple(() for _ in lines)
        shapes = [_zone_shape(zone) for zone in zones]
        bounds = [tuple(shape.bounds) if not shape.is_empty else None for shape in shapes]
        areas: list[tuple[BaseGeometry, tuple[float, ...]]] = []
        for i in sorted(selected):
            own = bounds[i]
            if own is None:
                continue
            area = shapes[i]
            for j in range(i):
                other = bounds[j]
                if other is not None and _bboxes_touch(own, other) and not area.is_empty:
                    area = area.difference(shapes[j])
            if not area.is_empty:
                areas.append((area, tuple(area.bounds)))
        return tuple(self._line(line, areas) for line in lines)

    @staticmethod
    def _line(
        line: Line, areas: Sequence[tuple[BaseGeometry, tuple[float, ...]]]
    ) -> tuple[tuple[float, float], ...]:
        if len(line) < 2 or not areas:
            return ()
        xs = [p[0] for p in line]
        ys = [p[1] for p in line]
        line_bounds = (min(xs), min(ys), max(xs), max(ys))
        near = [(area, b) for area, b in areas if _bboxes_touch(line_bounds, b)]
        if not near:
            return ()
        found: list[tuple[float, float]] = []
        offset = 0.0
        for a, b in zip(line, line[1:], strict=False):
            length = math.dist(a, b)
            if length == 0.0:
                continue
            seg_bounds = (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))
            segment: LineString | None = None
            for area, area_bounds in near:
                if not _bboxes_touch(seg_bounds, area_bounds):
                    continue
                segment = segment if segment is not None else LineString((a, b))
                for part in _line_parts(segment.intersection(area)):
                    along = [
                        ((x - a[0]) * (b[0] - a[0]) + (y - a[1]) * (b[1] - a[1])) / length
                        for x, y in part.coords
                    ]
                    start = max(0.0, min(along))
                    end = min(length, max(along))
                    if end > start:
                        found.append((offset + start, offset + end))
            offset += length
        return _merge(found)

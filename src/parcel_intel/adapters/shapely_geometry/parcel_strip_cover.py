"""Áreas de una franja por clase de parcela y núcleo no camino (historia #443, ADR 0087).

Lo solapado se asigna por prioridad camino > no camino > otra. El núcleo es la región no camino
(unión de las parcelas no camino menos la unión de las de camino) erosionada la tolerancia y
recortada a la franja: la unión va antes de erosionar, así que el lindero entre dos fincas no
camino no resta. Sin red ni E/S. Nada de lo que sale es una geometría: solo áreas y un recuento.
"""

import logging
import math
from collections.abc import Sequence

import shapely
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry

from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.parcel_strip import ParcelStripCover

_LOG = logging.getLogger(__name__)
_SRID = 25830
_MIN_AREA_M2 = 1e-6


def _area_parts(shape: BaseGeometry) -> BaseGeometry:
    """Solo las partes de dimensión 2 (una intersección puede dejar líneas o puntos)."""
    if shape.is_empty:
        return shape
    if isinstance(shape, Polygon | MultiPolygon):
        return shape
    polygons: list[Polygon] = []
    for part in getattr(shape, "geoms", ()):
        found = _area_parts(part)
        if isinstance(found, Polygon):
            polygons.append(found)
        elif isinstance(found, MultiPolygon):
            polygons.extend(found.geoms)
    return MultiPolygon(polygons)


def _valid(shape: BaseGeometry) -> BaseGeometry:
    if shape.is_valid:
        return shape
    _LOG.warning("geometría inválida; se repara con make_valid antes de medir")
    return _area_parts(shapely.make_valid(shape))


def _shape(geometry: Geometry) -> BaseGeometry:
    polygons = [_valid(Polygon(ring)) for ring in geometry.rings if len(ring) >= 4]
    if not polygons:
        return Polygon()
    return _area_parts(shapely.unary_union(polygons))


def _union(geometries: Sequence[Geometry]) -> BaseGeometry:
    shapes = [s for s in (_shape(g) for g in geometries) if not s.is_empty]
    if not shapes:
        return Polygon()
    return _area_parts(shapely.unary_union(shapes))


def _minus(shape: BaseGeometry, other: BaseGeometry) -> BaseGeometry:
    if shape.is_empty or other.is_empty:
        return shape
    return _area_parts(shape.difference(other))


def _parts(shape: BaseGeometry) -> list[Polygon]:
    if isinstance(shape, Polygon):
        return [] if shape.is_empty else [shape]
    return [p for p in getattr(shape, "geoms", ()) if isinstance(p, Polygon) and not p.is_empty]


class ShapelyParcelStripCover:
    """Implementa `ParcelStripCoverPort` con `shapely` (ADR 0032). Erosiona con
    `buffer(-t)` por defecto, exacto en las esquinas convexas."""

    def cover(
        self,
        strip: Geometry,
        road: Sequence[Geometry],
        non_road: Sequence[Geometry],
        other: Sequence[Geometry],
        tolerance_m: float,
    ) -> ParcelStripCover:
        if not (math.isfinite(tolerance_m) and tolerance_m >= 0.0):
            raise ValueError("la tolerancia debe ser finita y no negativa")
        for geometry in (strip, *road, *non_road, *other):
            if geometry.srid != _SRID:
                raise ValueError(f"geometría en EPSG:{geometry.srid}, se esperaba 25830")
        if not strip.rings:
            return ParcelStripCover(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0)
        strip_shape = _shape(strip)
        road_union = _union(road)
        non_road_union = _union(non_road)
        other_union = _union(other)

        road_in = _area_parts(strip_shape.intersection(road_union))
        non_road_region = _minus(non_road_union, road_union)
        non_road_in = _area_parts(strip_shape.intersection(non_road_region))
        other_in = _minus(
            _minus(_area_parts(strip_shape.intersection(other_union)), road_union),
            non_road_union,
        )
        eroded = (
            _area_parts(non_road_region.buffer(-tolerance_m))
            if tolerance_m > 0.0 and not non_road_region.is_empty
            else non_road_region
        )
        core = _area_parts(strip_shape.intersection(eroded))
        core_parts = _parts(core)
        core_area = float(core.area) if core_parts else 0.0
        largest = max((float(p.area) for p in core_parts), default=0.0)
        count = 0
        if core_area > _MIN_AREA_M2:
            for geometry in non_road:
                shape = _shape(geometry)
                if shape.is_empty or not shape.intersects(core):
                    continue
                if _area_parts(shape.intersection(core)).area > _MIN_AREA_M2:
                    count += 1
        return ParcelStripCover(
            strip_area_m2=float(strip_shape.area),
            road_m2=float(road_in.area),
            non_road_m2=float(non_road_in.area),
            other_m2=float(other_in.area),
            core_m2=core_area,
            largest_core_patch_m2=largest,
            non_road_parcel_count=count,
        )

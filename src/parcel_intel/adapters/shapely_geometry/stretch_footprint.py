"""Píxeles puros de la franja de un tramo y de sus parcelas colindantes (historia #954, ADR 0165).

Franja del tramo = franja de su vía ∩ pasillo plano alrededor del tramo. Colindantes = parcelas
que tocan la franja (<= `TOUCH_M`) dentro de una banda alrededor de ella y fuera de la franja de
cualquier vía pecuaria ampliada `EXCLUSION_M`. Píxel puro = su cuadrado de 10 m entero dentro de
la región. Sin red ni E/S; solo cuentas y píxeles: ninguna geometría sale de aquí.
"""

import math
from collections.abc import Sequence

import numpy as np
import shapely
from shapely.geometry import LineString, MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry

from parcel_intel.domain.geometry import Geometry, Line
from parcel_intel.domain.sentinel_ndvi_signal import (
    CORRIDOR_M,
    EXCLUSION_M,
    NEIGHBOUR_BAND_M,
    PIXEL_SIZE_M,
    TOUCH_M,
    PixelKey,
    StretchFootprint,
)

_SRID = 25830
_MIN_AREA_M2 = 1e-6


def _area_parts(shape: BaseGeometry) -> BaseGeometry:
    """Solo las partes de dimensión 2 (una intersección puede dejar líneas o puntos)."""
    if shape.is_empty or isinstance(shape, Polygon | MultiPolygon):
        return shape
    polygons: list[Polygon] = []
    for part in getattr(shape, "geoms", ()):
        found = _area_parts(part)
        if isinstance(found, Polygon):
            polygons.append(found)
        elif isinstance(found, MultiPolygon):
            polygons.extend(found.geoms)
    return MultiPolygon(polygons)


def _shape(geometry: Geometry) -> BaseGeometry:
    polygons: list[BaseGeometry] = []
    for ring in geometry.rings:
        if len(ring) < 4:
            continue
        polygon = Polygon(ring)
        polygons.append(polygon if polygon.is_valid else shapely.make_valid(polygon))
    if not polygons:
        return Polygon()
    return _area_parts(shapely.unary_union(polygons))


def _union(geometries: Sequence[Geometry]) -> BaseGeometry:
    shapes = [s for s in (_shape(g) for g in geometries) if not s.is_empty]
    return _area_parts(shapely.unary_union(shapes)) if shapes else Polygon()


def _pure_pixels(region: BaseGeometry) -> frozenset[PixelKey]:
    """Cuadrados de 10 m de la rejilla global cubiertos por `region`, parte a parte."""
    size = PIXEL_SIZE_M
    found: set[PixelKey] = set()
    parts = [region] if isinstance(region, Polygon) else list(getattr(region, "geoms", ()))
    for part in parts:
        if not isinstance(part, Polygon) or part.is_empty:
            continue
        min_x, min_y, max_x, max_y = part.bounds
        i0, i1 = math.floor(min_x / size), math.ceil(max_x / size)
        j0, j1 = math.floor(min_y / size), math.ceil(max_y / size)
        if i1 <= i0 or j1 <= j0:
            continue
        grid_i, grid_j = np.meshgrid(np.arange(i0, i1), np.arange(j0, j1), indexing="ij")
        ii, jj = grid_i.ravel(), grid_j.ravel()
        boxes = shapely.box(ii * size, jj * size, (ii + 1) * size, (jj + 1) * size)
        shapely.prepare(part)
        inside = shapely.contains(part, boxes)
        found.update(zip(ii[inside].tolist(), jj[inside].tolist(), strict=True))
    return frozenset(found)


class ShapelyStretchFootprint:
    """Implementa `StretchFootprintPort` con `shapely` (ADR 0165)."""

    def footprint(
        self,
        stretch: Line,
        route_strip: Sequence[Geometry],
        all_strips: Sequence[Geometry],
        parcels: Sequence[Geometry],
    ) -> StretchFootprint:
        for geometry in (*route_strip, *all_strips, *parcels):
            if geometry.srid != _SRID:
                raise ValueError(f"geometría en EPSG:{geometry.srid}, se esperaba 25830")
        empty = StretchFootprint(0.0, frozenset(), frozenset(), 0)
        if len(stretch) < 2:
            return empty
        route_union = _union(route_strip)
        if route_union.is_empty:
            return empty
        corridor = LineString(stretch).buffer(CORRIDOR_M, cap_style="flat")
        strip = _area_parts(route_union.intersection(corridor))
        if strip.is_empty or strip.area <= _MIN_AREA_M2:
            return empty
        strips_union = _area_parts(shapely.unary_union([route_union, _union(all_strips)]))
        allowed = _area_parts(
            strip.buffer(EXCLUSION_M + NEIGHBOUR_BAND_M).difference(
                strips_union.buffer(EXCLUSION_M)
            )
        )
        parts: list[BaseGeometry] = []
        for parcel in parcels:
            shape = _shape(parcel)
            if shape.is_empty or shape.distance(strip) > TOUCH_M:
                continue
            piece = _area_parts(shape.intersection(allowed))
            if not piece.is_empty and piece.area > _MIN_AREA_M2:
                parts.append(piece)
        neighbour = _area_parts(shapely.unary_union(parts)) if parts else Polygon()
        return StretchFootprint(
            strip_area_m2=float(strip.area),
            strip_pixels=_pure_pixels(strip),
            neighbour_pixels=_pure_pixels(neighbour),
            neighbour_parcels=len(parts),
        )

"""Área de una franja cubierta por recintos SIGPAC, por uso (historia #241, ADR 0071).

Lo solapado entre recintos se asigna al primero en el orden recibido (`record_number`); una
isla dentro del hueco de otro recinto cuenta con su propio uso. Sin red ni E/S.
"""

import logging
from collections.abc import Sequence

import shapely
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry

from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.sigpac_enclosure import SIGPAC_SRID, SigpacEnclosure
from parcel_intel.domain.strip_occupation import StripCover, UseArea

_LOG = logging.getLogger(__name__)
_MIN_AREA_M2 = 1e-9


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


def _strip_shape(strip: Geometry) -> BaseGeometry:
    polygons = [_valid(Polygon(ring)) for ring in strip.rings if len(ring) >= 4]
    return _area_parts(shapely.unary_union(polygons))


def _enclosure_shape(enclosure: SigpacEnclosure) -> BaseGeometry:
    shape = MultiPolygon([Polygon(p.exterior, p.holes) for p in enclosure.parts])
    return _valid(shape)


class ShapelyEnclosureCover:
    """Implementa `EnclosureCoverPort` con `shapely` (ADR 0032)."""

    def cover(self, strip: Geometry, enclosures: Sequence[SigpacEnclosure]) -> StripCover:
        if strip.srid != SIGPAC_SRID:
            raise ValueError(f"la franja está en EPSG:{strip.srid}, se esperaba 25830")
        for enclosure in enclosures:
            if enclosure.srid != SIGPAC_SRID:
                raise ValueError(f"un recinto está en EPSG:{enclosure.srid}, se esperaba 25830")
        if not strip.rings:
            return StripCover(0.0, ())
        strip_shape = _strip_shape(strip)
        covered: BaseGeometry = Polygon()
        areas: dict[str, float] = {}
        for enclosure in enclosures:
            shape = _enclosure_shape(enclosure)
            if not shape.intersects(strip_shape):
                continue
            piece = _area_parts(shape.intersection(strip_shape))
            if not covered.is_empty:
                piece = _area_parts(piece.difference(covered))
            if piece.is_empty or piece.area <= _MIN_AREA_M2:
                continue
            areas[enclosure.use_code] = areas.get(enclosure.use_code, 0.0) + piece.area
            covered = covered.union(piece)
        by_use = tuple(
            UseArea(code, areas[code]) for code in sorted(areas) if areas[code] > _MIN_AREA_M2
        )
        return StripCover(float(strip_shape.area), by_use)

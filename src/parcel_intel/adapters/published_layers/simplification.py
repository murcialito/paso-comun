"""Simplificación de geometrías antes de publicar (historia #84).

Se aplica en EPSG:25830, antes de reproyectar, y parte a parte: si una parte quedara
vacía o degenerada, se conserva la original (nunca se pierde una parte, lección 0001).
Conserva el tipo (superficie o líneas) y el número de partes.
"""

from dataclasses import replace

from shapely.geometry import LineString, Polygon

from parcel_intel.domain.geometry import (
    Geometry,
    Line,
    MultiLineGeometry,
    PolygonPart,
    Ring,
    TrailShape,
)
from parcel_intel.domain.planning_zone import PlanningZone
from parcel_intel.domain.public_utility_forest import PublicUtilityForestPiece
from parcel_intel.domain.trail import Trail
from parcel_intel.domain.watercourse_easement import WatercourseEasementPiece


def _ring(ring: Ring, tolerance_m: float) -> Ring:
    if len(ring) < 4:
        return ring
    simplified = Polygon(ring).simplify(tolerance_m, preserve_topology=True)
    if (
        simplified.is_empty
        or not isinstance(simplified, Polygon)
        or not simplified.is_valid
        or simplified.area <= 0
    ):
        return ring
    return tuple((float(x), float(y)) for x, y in simplified.exterior.coords)


def _line(line: Line, tolerance_m: float) -> Line:
    if len(line) < 3:
        return line
    simplified = LineString(line).simplify(tolerance_m, preserve_topology=True)
    if simplified.is_empty or not isinstance(simplified, LineString):
        return line
    coords = tuple((float(x), float(y)) for x, y in simplified.coords)
    return coords if len(coords) >= 2 else line


def simplify_polygon(geometry: Geometry, tolerance_m: float) -> Geometry:
    """Anillo a anillo; conserva el número de partes (historias #84 y #224)."""
    return Geometry(
        rings=tuple(_ring(ring, tolerance_m) for ring in geometry.rings), srid=geometry.srid
    )


def simplify_shape(shape: TrailShape, tolerance_m: float) -> TrailShape:
    if isinstance(shape, Geometry):
        return simplify_polygon(shape, tolerance_m)
    return MultiLineGeometry(
        lines=tuple(_line(line, tolerance_m) for line in shape.lines), srid=shape.srid
    )


def simplify_layer(trails: tuple[Trail, ...], tolerance_m: float) -> tuple[Trail, ...]:
    return tuple(
        replace(trail, geometry=simplify_shape(trail.geometry, tolerance_m)) for trail in trails
    )


def simplify_pieces[P: (PublicUtilityForestPiece, WatercourseEasementPiece)](
    pieces: tuple[P, ...], tolerance_m: float
) -> tuple[P, ...]:
    """Piezas de superficies simplificadas en EPSG:25830 (historias #224 y #251)."""
    return tuple(
        replace(piece, geometry=simplify_polygon(piece.geometry, tolerance_m)) for piece in pieces
    )


def _ring_coords(polygon: Polygon) -> Ring:
    return tuple((float(x), float(y)) for x, y in polygon.exterior.coords)


def _part(part: PolygonPart, tolerance_m: float) -> PolygonPart:
    """Una parte con huecos simplificada con `preserve_topology`; conserva el exterior y los
    huecos que no desaparecen. Si el resultado no es un polígono válido, la parte original."""
    original = Polygon(part.exterior, part.holes)
    simplified = original.simplify(tolerance_m, preserve_topology=True)
    if (
        simplified.is_empty
        or not isinstance(simplified, Polygon)
        or not simplified.is_valid
        or simplified.area <= 0
    ):
        return part
    holes = tuple(
        tuple((float(x), float(y)) for x, y in interior.coords)
        for interior in simplified.interiors
        if len(interior.coords) >= 4
    )
    return PolygonPart(exterior=_ring_coords(simplified), holes=holes)


def simplify_polygon_parts(
    zones: tuple[PlanningZone, ...], tolerance_m: float
) -> tuple[PlanningZone, ...]:
    """Zonas de planeamiento simplificadas en EPSG:25830, parte a parte y con sus huecos
    (historia #401). Conserva el número de partes."""
    return tuple(
        replace(zone, parts=tuple(_part(part, tolerance_m) for part in zone.parts))
        for zone in zones
    )

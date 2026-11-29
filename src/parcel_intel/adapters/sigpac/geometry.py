"""De los anillos crudos de un recinto (grados, EPSG:4258) a partes con huecos en EPSG:25830
(historia #239, ADR 0069). Orden fijo:

1. Clasificar por área con signo (convención Shapefile): horario = exterior, antihorario =
   hueco. Sin ningún anillo horario, todos son exteriores y el recinto queda reparado.
2. Cada hueco va al exterior de menor área que **cubre el hueco entero**; si ninguno lo cubre,
   al de menor área que contiene su `representative_point()`; un hueco huérfano pasa a
   exterior y el recinto queda reparado. (Solo el punto representativo, como decía el diseño,
   asigna mal un hueco que rodea una isla anidada del mismo registro: el punto cae en la isla.
   Desviación anotada en el ADR 0069.)
3. Reproyectar con un único `Transformer` EPSG:4258 → EPSG:25830, `always_xy=True`.
4. Si el `MultiPolygon` es válido, tal cual; si no, `make_valid` y solo las partes de
   dimensión 2, reparado. Sin ninguna parte, el recinto no es reparable.
"""

from dataclasses import dataclass

from pyproj import Transformer
from shapely import make_valid
from shapely.geometry import GeometryCollection, MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry

from parcel_intel.adapters.sigpac.shapefile import RawRing
from parcel_intel.domain.sigpac_enclosure import EnclosurePart

_TRANSFORMER = Transformer.from_crs("EPSG:4258", "EPSG:25830", always_xy=True)


@dataclass(frozen=True)
class EnclosureGeometry:
    parts: tuple[EnclosurePart, ...]  # vacía = no reparable
    repaired: bool


def _signed_area(ring: RawRing) -> float:
    total = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:], strict=False):
        total += x1 * y2 - x2 * y1
    return total / 2.0


def _closed(ring: RawRing) -> RawRing:
    return ring if ring[0] == ring[-1] else (*ring, ring[0])


def _project(ring: RawRing) -> RawRing:
    xs, ys = _TRANSFORMER.transform([p[0] for p in ring], [p[1] for p in ring])
    return tuple((float(x), float(y)) for x, y in zip(xs, ys, strict=True))


def _polygons(geometry: BaseGeometry) -> list[Polygon]:
    if isinstance(geometry, Polygon):
        return [] if geometry.is_empty else [geometry]
    if isinstance(geometry, MultiPolygon | GeometryCollection):
        return [p for g in geometry.geoms for p in _polygons(g)]
    return []


def _ring_coords(coords: object) -> RawRing:
    return tuple((float(x), float(y)) for x, y, *_ in coords)  # type: ignore[attr-defined]


def _to_part(polygon: Polygon) -> EnclosurePart:
    return EnclosurePart(
        exterior=_ring_coords(polygon.exterior.coords),
        holes=tuple(_ring_coords(interior.coords) for interior in polygon.interiors),
    )


def build_enclosure_geometry(rings: tuple[RawRing, ...]) -> EnclosureGeometry:
    repaired = False
    closed: list[RawRing] = []
    for ring in rings:
        if not ring:
            continue
        candidate = _closed(ring)
        if candidate is not ring:
            repaired = True
        if len(candidate) < 4:
            repaired = True  # anillo degenerado: no forma polígono
            continue
        closed.append(candidate)
    if not closed:
        return EnclosureGeometry(parts=(), repaired=True)

    # 1. Clasificación por orientación (Shapefile: exterior horario, área con signo < 0).
    exteriors = [ring for ring in closed if _signed_area(ring) < 0]
    holes = [ring for ring in closed if _signed_area(ring) >= 0]
    if not exteriors:
        exteriors, holes, repaired = closed, [], True

    # 2. Cada hueco al exterior más pequeño que contiene su punto representativo.
    exterior_polygons = [Polygon(ring) for ring in exteriors]
    assigned: list[list[RawRing]] = [[] for _ in exteriors]
    for hole in holes:
        hole_polygon = Polygon(hole)
        containing = [
            (abs(_signed_area(exteriors[i])), i)
            for i, polygon in enumerate(exterior_polygons)
            if polygon.covers(hole_polygon)
        ]
        if not containing:
            point = hole_polygon.representative_point()
            containing = [
                (abs(_signed_area(exteriors[i])), i)
                for i, polygon in enumerate(exterior_polygons)
                if polygon.contains(point)
            ]
        if containing:
            assigned[min(containing)[1]].append(hole)
        else:
            exteriors.append(hole)  # hueco huérfano: se trata como exterior
            assigned.append([])
            repaired = True

    # 3. Reproyección de todos los vértices.
    projected = [
        Polygon(_project(exterior), [_project(hole) for hole in own])
        for exterior, own in zip(exteriors, assigned, strict=True)
    ]

    # 4. Validez: tal cual o `make_valid` conservando solo las partes de dimensión 2.
    multipolygon = MultiPolygon(projected)
    if multipolygon.is_valid:
        polygons = list(multipolygon.geoms)
    else:
        polygons = _polygons(make_valid(multipolygon))
        repaired = True
    return EnclosureGeometry(parts=tuple(_to_part(p) for p in polygons), repaired=repaired)

"""Polígonos publicados válidos tal como quedan en el fichero (historia #224, ADR 0067).

Al reproyectar a EPSG:4326 y redondear a 6 decimales (≈0,1 m), una astilla estrecha puede
cruzarse consigo misma o con otra parte. Las capas de superficies se comprueban con
`shapely.is_valid` sobre lo que se va a escribir y, si no valen, se reparan de forma
determinista con `make_valid`: solo partes de área > 0, sin huecos, redondeo, orden
lexicográfico y nueva comprobación. Si la reparación deja la pieza vacía, con huecos o
inválida, `PublishedLayerError`. No se aplica a las vías pecuarias (deuda del ADR 0067).

`valid_polygon_parts_geojson` (historia #401, ADR 0119) hace lo mismo con polígonos con
huecos (planeamiento): la reparación conserva los huecos de cada parte.
"""

from collections.abc import Iterable, Sequence
from typing import cast

import shapely
from shapely.geometry import MultiPolygon, Polygon, shape
from shapely.geometry.base import BaseGeometry
from shapely.validation import explain_validity

from parcel_intel.adapters.published_layers.geometry import shape_to_geojson
from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.adapters.published_layers.projection import DECIMALS, to_lonlat
from parcel_intel.domain.geometry import Geometry, PolygonPart, Ring

_Position = list[float]


def _polygon_parts(geometry: BaseGeometry) -> list[Polygon]:
    """Partes de dimensión 2 y área > 0 de lo que devuelve `make_valid` (que puede ser
    una colección con líneas o puntos sueltos)."""
    if isinstance(geometry, Polygon):
        return [geometry] if not geometry.is_empty and geometry.area > 0 else []
    parts: list[Polygon] = []
    for part in getattr(geometry, "geoms", ()):
        parts.extend(_polygon_parts(part))
    return parts


def _rounded_ring(polygon: Polygon) -> list[_Position]:
    ring = [
        [round(float(x), DECIMALS), round(float(y), DECIMALS)]
        for x, y, *_ in polygon.exterior.coords
    ]
    if ring[0] != ring[-1]:
        ring.append(list(ring[0]))
    return ring


def _document(rings: list[list[_Position]]) -> dict[str, object]:
    if len(rings) == 1:
        return {"type": "Polygon", "coordinates": [rings[0]]}
    return {"type": "MultiPolygon", "coordinates": [[ring] for ring in rings]}


def valid_polygon_geojson(shape_: Geometry, label: str) -> tuple[dict[str, object], bool]:
    """Geometría GeoJSON publicada (EPSG:4326, 6 decimales) válida y si hubo que repararla.

    Sin nada que reparar, la salida es la de `shape_to_geojson` byte a byte."""
    geometry = shape_to_geojson(shape_, label)
    published = shape(geometry)
    if published.is_valid:
        return geometry, False

    parts = _polygon_parts(shapely.make_valid(published))
    if not parts:
        raise PublishedLayerError(f"{label}: polígono degenerado tras reproyectar y redondear")
    if any(len(part.interiors) > 0 for part in parts):
        raise PublishedLayerError(f"{label}: la reparación crea huecos")
    rings = sorted(_rounded_ring(part) for part in parts)
    if any(len(ring) < 4 for ring in rings):
        raise PublishedLayerError(f"{label}: polígono degenerado tras reparar")
    repaired = _document(rings)
    check = cast(Polygon | MultiPolygon, shape(repaired))
    if not check.is_valid:
        raise PublishedLayerError(
            f"{label}: polígono no válido tras reparar: {explain_validity(check)}"
        )
    return repaired, True


def _closed(ring: Ring) -> Ring:
    return ring if ring[0] == ring[-1] else (*ring, ring[0])


def _rounded(coords: Iterable[Sequence[float]]) -> list[_Position] | None:
    """Anillo redondeado, sin posiciones consecutivas repetidas y cerrado; `None` si el
    redondeo lo deja sin área (menos de 4 posiciones o área nula: una astilla que
    `make_valid` corta en un nodo nuevo puede colapsar en un punto al redondear)."""
    ring: list[_Position] = []
    for c in coords:
        position = [round(float(c[0]), DECIMALS), round(float(c[1]), DECIMALS)]
        if not ring or ring[-1] != position:
            ring.append(position)
    if ring and ring[0] != ring[-1]:
        ring.append(list(ring[0]))
    if len(ring) < 4 or Polygon(ring).area <= 0:
        return None
    return ring


def _parts_document(polygons: list[list[list[_Position]]]) -> dict[str, object]:
    if len(polygons) == 1:
        return {"type": "Polygon", "coordinates": polygons[0]}
    return {"type": "MultiPolygon", "coordinates": polygons}


def valid_polygon_parts_geojson(
    parts: tuple[PolygonPart, ...], label: str
) -> tuple[dict[str, object], bool]:
    """Geometría GeoJSON publicada (EPSG:4326, 6 decimales) de polígonos CON huecos, válida
    tal como se escribe, y si hubo que repararla (historia #401).

    Una parte da `Polygon` `[exterior, *huecos]`; varias, `MultiPolygon`. Si lo publicado no
    es válido: `make_valid`, partes de área > 0 con sus huecos, redondeo (se descartan los
    anillos que el redondeo deja sin área), orden determinista (huecos ordenados dentro de
    cada parte y partes ordenadas) y nueva comprobación. Vacía o
    inválida tras reparar: `PublishedLayerError` con `label` (capa, municipio e id)."""
    if not parts:
        raise PublishedLayerError(f"{label} sin geometría")
    polygons = [
        [to_lonlat(_closed(ring)) for ring in (part.exterior, *part.holes)] for part in parts
    ]
    geometry = _parts_document(polygons)
    published = shape(geometry)
    if published.is_valid:
        return geometry, False

    repaired_parts = _polygon_parts(shapely.make_valid(published))
    if not repaired_parts:
        raise PublishedLayerError(f"{label}: polígono degenerado tras reproyectar y redondear")
    rebuilt: list[list[list[_Position]]] = []
    for part in repaired_parts:
        exterior = _rounded(part.exterior.coords)
        if exterior is None:
            continue  # astilla sin área tras redondear
        holes = sorted(
            hole
            for hole in (_rounded(interior.coords) for interior in part.interiors)
            if hole is not None
        )
        rebuilt.append([exterior, *holes])
    if not rebuilt:
        raise PublishedLayerError(f"{label}: polígono degenerado tras reparar")
    rebuilt.sort()
    repaired = _parts_document(rebuilt)
    check = cast(Polygon | MultiPolygon, shape(repaired))
    if not check.is_valid:
        raise PublishedLayerError(
            f"{label}: polígono no válido tras reparar: {explain_validity(check)}"
        )
    return repaired, True


def _dedupe_ring(ring: list[_Position]) -> list[_Position]:
    out: list[_Position] = []
    for position in ring:
        if not out or out[-1] != position:
            out.append(position)
    # Un anillo válido tiene al menos 4 posiciones; si quedara menos, no se toca.
    return out if len(out) >= 4 else ring


def drop_repeated_vertices(geometry: dict[str, object]) -> dict[str, object]:
    """Quita los vértices consecutivos idénticos de cada anillo (historia #877): sin
    pérdida, la figura, el área y el conjunto de vértices únicos son los mismos."""
    coordinates = geometry["coordinates"]
    if geometry["type"] == "Polygon":
        rings = cast("list[list[_Position]]", coordinates)
        return {"type": "Polygon", "coordinates": [_dedupe_ring(r) for r in rings]}
    polygons = cast("list[list[list[_Position]]]", coordinates)
    return {
        "type": "MultiPolygon",
        "coordinates": [[_dedupe_ring(r) for r in rings] for rings in polygons],
    }

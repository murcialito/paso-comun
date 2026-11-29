"""Polígonos publicados válidos tal como quedan en el fichero (historia #224, ADR 0067).

Al reproyectar a EPSG:4326 y redondear a 6 decimales (≈0,1 m), una astilla estrecha puede
cruzarse consigo misma o con otra parte. Las capas de superficies se comprueban con
`shapely.is_valid` sobre lo que se va a escribir y, si no valen, se reparan de forma
determinista con `make_valid`: solo partes de área > 0, sin huecos, redondeo, orden
lexicográfico y nueva comprobación. Si la reparación deja la pieza vacía, con huecos o
inválida, `PublishedLayerError`. No se aplica a las vías pecuarias (deuda del ADR 0067).
"""

from typing import cast

import shapely
from shapely.geometry import MultiPolygon, Polygon, shape
from shapely.geometry.base import BaseGeometry
from shapely.validation import explain_validity

from parcel_intel.adapters.published_layers.geometry import shape_to_geojson
from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.adapters.published_layers.projection import DECIMALS
from parcel_intel.domain.geometry import Geometry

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

"""Caja en EPSG:4326 y texto de la consulta a Overpass (ADR 0121 §2). Sin etiquetas: la salida
`out skel geom` no las lleva; el tipo lo da la consulta."""

import math

from pyproj import Transformer

from parcel_intel.domain.geometry import BBox
from parcel_intel.domain.osm_road import OsmRoadClass
from parcel_intel.domain.physical_barrier import OSM_BBOX_PAD_M, BarrierKind

_SCALE = 100_000  # 5 decimales

_FILTERS: dict[BarrierKind, str] = {
    "gate": '"barrier"="gate"',
    "fence": '"barrier"="fence"',
    "access_private": '"access"="private"',
    "access_no": '"access"="no"',
}


def padded_bbox(bbox: BBox, pad_m: float = OSM_BBOX_PAD_M) -> BBox:
    minx, miny, maxx, maxy = bbox
    return (minx - pad_m, miny - pad_m, maxx + pad_m, maxy + pad_m)


def _round_down(value: float) -> float:
    rounded = math.floor(value * _SCALE) / _SCALE
    while rounded > value:
        rounded -= 1 / _SCALE
    return rounded


def _round_up(value: float) -> float:
    rounded = math.ceil(value * _SCALE) / _SCALE
    while rounded < value:
        rounded += 1 / _SCALE
    return rounded


def bbox_4326(bbox_25830: BBox) -> tuple[float, float, float, float]:
    """(sur, oeste, norte, este) en grados: las cuatro esquinas de la caja ampliada, pasadas a
    EPSG:4326 y redondeadas hacia fuera a 5 decimales (clave de caché estable)."""
    minx, miny, maxx, maxy = padded_bbox(bbox_25830)
    transformer = Transformer.from_crs(25830, 4326, always_xy=True)
    corners = [
        transformer.transform(x, y)
        for x, y in ((minx, miny), (minx, maxy), (maxx, miny), (maxx, maxy))
    ]
    lons = [lon for lon, _ in corners]
    lats = [lat for _, lat in corners]
    return (
        _round_down(min(lats)),
        _round_down(min(lons)),
        _round_up(max(lats)),
        _round_up(max(lons)),
    )


def build_query(bbox_25830: BBox, kind: BarrierKind) -> str:
    south, west, north, east = bbox_4326(bbox_25830)
    selector = _FILTERS[kind]
    return (
        f"[out:json][timeout:120][bbox:{south:.5f},{west:.5f},{north:.5f},{east:.5f}];"
        f"(node[{selector}];way[{selector}];);out skel geom;"
    )


_LINK_CLASSES: frozenset[OsmRoadClass] = frozenset(
    {"motorway", "trunk", "primary", "secondary", "tertiary"}
)


def build_road_query(bbox_25830: BBox, road_class: OsmRoadClass) -> str:
    """Consulta de viales de una clase (historia #1028): solo `way`, `out skel geom` (sin
    etiquetas). De `motorway` a `tertiary` incluye su `_link`. Misma caja que `build_query`."""
    south, west, north, east = bbox_4326(bbox_25830)
    if road_class in _LINK_CLASSES:
        selector = f'"highway"~"^({road_class}|{road_class}_link)$"'
    else:
        selector = f'"highway"="{road_class}"'
    return (
        f"[out:json][timeout:180][bbox:{south:.5f},{west:.5f},{north:.5f},{east:.5f}];"
        f"(way[{selector}];);out skel geom;"
    )

"""Lectura de las respuestas de Overpass con lista blanca (ADR 0121).

De cada elemento solo se lee `type`, `id` (para ordenar), `lat`/`lon` o `geometry`. Todo lo
demás, `tags` incluidas, se ignora: ningún valor de OSM llega al dominio."""

import json
import math
from typing import TypedDict

from pyproj import Transformer

from parcel_intel.domain.geometry import Point
from parcel_intel.domain.osm_road import OsmRoad, OsmRoadClass
from parcel_intel.domain.physical_barrier import BarrierKind, PhysicalBarrier


class OverpassResponseError(Exception):
    """La respuesta no es un resultado válido de Overpass. El mensaje no repite valores."""


class RawElement(TypedDict):
    type: str
    id: int
    points: list[tuple[float, float]]  # (lon, lat)


def _finite(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise OverpassResponseError("coordenada no válida")
    return float(value)


def _load(body: bytes) -> dict[str, object]:
    try:
        data = json.loads(body)
    except (ValueError, UnicodeDecodeError) as exc:
        raise OverpassResponseError("la respuesta no es JSON") from exc
    if not isinstance(data, dict):
        raise OverpassResponseError("la respuesta no es un objeto JSON")
    return data


def _timestamp(data: dict[str, object]) -> str:
    meta = data.get("osm3s")
    stamp = meta.get("timestamp_osm_base") if isinstance(meta, dict) else None
    if not isinstance(stamp, str) or not stamp:
        raise OverpassResponseError("falta osm3s.timestamp_osm_base")
    return stamp


def _elements(data: dict[str, object]) -> list[RawElement]:
    elements = data.get("elements")
    if not isinstance(elements, list):
        raise OverpassResponseError("falta la lista elements")
    result: list[RawElement] = []
    for element in elements:
        if not isinstance(element, dict):
            raise OverpassResponseError("elemento no válido")
        kind, identifier = element.get("type"), element.get("id")
        if kind not in ("node", "way") or isinstance(identifier, bool):
            raise OverpassResponseError("elemento sin tipo o id válidos")
        if not isinstance(identifier, int):
            raise OverpassResponseError("elemento sin tipo o id válidos")
        if kind == "node":
            points = [(_finite(element.get("lon")), _finite(element.get("lat")))]
        else:
            geometry = element.get("geometry")
            if not isinstance(geometry, list) or len(geometry) < 2:
                raise OverpassResponseError("vía con menos de 2 puntos")
            points = []
            for vertex in geometry:
                if not isinstance(vertex, dict):
                    raise OverpassResponseError("vértice nulo en una vía")
                points.append((_finite(vertex.get("lon")), _finite(vertex.get("lat"))))
        result.append({"type": str(kind), "id": identifier, "points": points})
    return result


def validate_response(body: bytes) -> str:
    """Comprueba por contenido, antes de cachear, que la respuesta es un resultado completo y
    sin etiquetas. Devuelve `timestamp_osm_base`. Un 200 no basta (lección de #589)."""
    data = _load(body)
    if "remark" in data:
        raise OverpassResponseError("la respuesta trae un remark de Overpass")
    stamp = _timestamp(data)
    elements = data.get("elements")
    if isinstance(elements, list) and any(isinstance(e, dict) and "tags" in e for e in elements):
        raise OverpassResponseError("la respuesta trae etiquetas")
    _elements(data)
    return stamp


def parse_timestamp(body: bytes) -> str:
    return _timestamp(_load(body))


def parse_barriers(body: bytes, kind: BarrierKind) -> tuple[PhysicalBarrier, ...]:
    """Barreras de una respuesta, en EPSG:25830, ordenadas por (tipo OSM, id) y sin el id.
    Ignora las etiquetas si llegaran (defensa en profundidad)."""
    elements = sorted(_elements(_load(body)), key=lambda e: (e["type"], e["id"]))
    transformer = Transformer.from_crs(4326, 25830, always_xy=True)
    barriers = []
    for element in elements:
        points: list[Point] = []
        for lon, lat in element["points"]:
            x, y = transformer.transform(lon, lat)
            points.append((float(x), float(y)))
        barriers.append(PhysicalBarrier(kind=kind, points=tuple(points)))
    return tuple(barriers)


def validate_roads_response(body: bytes) -> str:
    """Como `validate_response` y, además, solo admite `way`: un `node` en una respuesta de
    viales la invalida (historia #1028)."""
    stamp = validate_response(body)
    if any(element["type"] != "way" for element in _elements(_load(body))):
        raise OverpassResponseError("la respuesta de viales trae un elemento que no es una vía")
    return stamp


def parse_roads(body: bytes, road_class: OsmRoadClass) -> tuple[OsmRoad, ...]:
    """Viales de una respuesta, en EPSG:25830, ordenados por id y sin él. Solo `way`."""
    elements = sorted(_elements(_load(body)), key=lambda e: (e["type"], e["id"]))
    transformer = Transformer.from_crs(4326, 25830, always_xy=True)
    roads = []
    for element in elements:
        if element["type"] != "way":
            raise OverpassResponseError("la respuesta de viales trae un elemento que no es una vía")
        points: list[Point] = []
        for lon, lat in element["points"]:
            x, y = transformer.transform(lon, lat)
            points.append((float(x), float(y)))
        roads.append(OsmRoad(road_class=road_class, points=tuple(points)))
    return tuple(roads)

"""Lectura de una página de la API Features del NGBE.

Solo se leen `id`, geometría, `codigo_ngbe`, `tipo`, `etiqueta`, `fuente` y `fecha`; el resto
de campos se ignora. Los errores nunca llevan el valor de un campo (la `etiqueta` puede ser
el nombre de una persona)."""

import json
import math
import re
from datetime import date
from typing import Any, TypedDict

_ID_RE = re.compile(r"\d+")
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


class RawNamedPlace(TypedDict):
    identifier: str
    lon: float
    lat: float
    class_code: str
    class_name: str
    label: str
    source_tag: str
    record_date: date


class NamedPlacePageError(ValueError):
    """Página ilegible; el mensaje no repite ningún valor."""


def _document(body: bytes) -> dict[str, Any]:
    try:
        document = json.loads(body)
    except (ValueError, UnicodeDecodeError) as exc:
        raise NamedPlacePageError("no es JSON") from exc
    if not isinstance(document, dict) or not isinstance(document.get("features"), list):
        raise NamedPlacePageError("sin lista de features")
    return document


def _text(properties: dict[str, Any], key: str) -> str:
    value = properties.get(key)
    if not isinstance(value, str):
        raise NamedPlacePageError(f"campo {key} ausente o no es texto")
    return value


def _feature(feature: object) -> RawNamedPlace:
    if not isinstance(feature, dict):
        raise NamedPlacePageError("feature no es un objeto")
    identifier = feature.get("id")
    if not isinstance(identifier, str) or not _ID_RE.fullmatch(identifier):
        raise NamedPlacePageError("id ausente o no numérico")
    geometry = feature.get("geometry")
    if not isinstance(geometry, dict) or geometry.get("type") != "Point":
        raise NamedPlacePageError("geometría que no es un Point")
    coordinates = geometry.get("coordinates")
    if not isinstance(coordinates, list) or len(coordinates) < 2:
        raise NamedPlacePageError("coordenadas ilegibles")
    lon, lat = coordinates[0], coordinates[1]
    if not all(isinstance(c, (int, float)) and not isinstance(c, bool) for c in (lon, lat)):
        raise NamedPlacePageError("coordenadas no numéricas")
    if not (math.isfinite(lon) and math.isfinite(lat) and -180 <= lon <= 180 and -90 <= lat <= 90):
        raise NamedPlacePageError("coordenadas fuera de rango")
    properties = feature.get("properties")
    if not isinstance(properties, dict):
        raise NamedPlacePageError("sin propiedades")
    raw_date = _text(properties, "fecha")
    if not _DATE_RE.fullmatch(raw_date):
        raise NamedPlacePageError("fecha con forma no válida")
    try:
        record_date = date.fromisoformat(raw_date)
    except ValueError as exc:
        raise NamedPlacePageError("fecha no válida") from exc
    return {
        "identifier": identifier,
        "lon": float(lon),
        "lat": float(lat),
        "class_code": _text(properties, "codigo_ngbe"),
        "class_name": _text(properties, "tipo"),
        "label": _text(properties, "etiqueta"),
        "source_tag": _text(properties, "fuente"),
        "record_date": record_date,
    }


def parse_named_places(body: bytes) -> list[RawNamedPlace]:
    """Todas las features de la página, validadas. Una página vacía da una lista vacía."""
    return [_feature(feature) for feature in _document(body)["features"]]


def parse_next_href(body: bytes) -> str | None:
    """`href` del enlace `rel=next`, o None si es la última página."""
    links = _document(body).get("links", [])
    if not isinstance(links, list):
        raise NamedPlacePageError("links no es una lista")
    for link in links:
        if isinstance(link, dict) and link.get("rel") == "next":
            href = link.get("href")
            return href if isinstance(href, str) and href else None
    return None


def parse_number_matched(body: bytes) -> int | None:
    value = _document(body).get("numberMatched")
    return value if isinstance(value, int) and not isinstance(value, bool) else None

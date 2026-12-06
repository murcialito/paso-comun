"""Huellas de los fotogramas de la Fototeca del CNIG por `GetFeatureInfo` (historia #626,
ADR de #621 §3).

`GetFeatureInfo` 1.3.0 en EPSG:4326 (orden lat,lon, como en la procedencia de las fixtures) con
una caja de ±0,0005° alrededor del punto y la capa de huellas del vuelo; GML. Se leen solo los
`*H_feature` (huellas; la capa de cobertura `*C_layer` se ignora) y, por lista blanca,
`cod_fotograma_a`, `fecha_fotograma`, `cod_vuelo`, `ruta_ftp` y `gml:boundedBy`. Ningún otro
campo pasa. Por la caché cruda: una respuesta que no es un GML de huellas no se cachea.
"""

import re
import xml.etree.ElementTree as ET

from pyproj import Transformer

from parcel_intel.adapters.raw_cache.cache import CachedRawFetcher
from parcel_intel.domain.historic_frame import (
    FRAME_SRID,
    FrameFlight,
    FrameFootprint,
    frame_server_path,
    frame_year,
)
from parcel_intel.ports.errors import FrameFootprintResponseError

from .client import WMS_URL

GFI_HALF_SIDE_DEG = 0.0005
_GML = "{http://www.opengis.net/gml}"
_NUMBER = r"-?[0-9]+(?:\.[0-9]+)?"
_COORDINATES_RE = re.compile(rf"({_NUMBER}),({_NUMBER}) ({_NUMBER}),({_NUMBER})")
_TO_WGS84 = Transformer.from_crs(FRAME_SRID, 4326, always_xy=True)
_FROM_WGS84 = Transformer.from_crs(4326, FRAME_SRID, always_xy=True)


def footprint_params(flight: FrameFlight, point_25830: tuple[float, float]) -> dict[str, str]:
    """Parámetros del `GetFeatureInfo` de un punto (EPSG:25830) y un vuelo."""
    lon, lat = _TO_WGS84.transform(point_25830[0], point_25830[1])
    bbox = (
        f"{lat - GFI_HALF_SIDE_DEG:.6f},{lon - GFI_HALF_SIDE_DEG:.6f},"
        f"{lat + GFI_HALF_SIDE_DEG:.6f},{lon + GFI_HALF_SIDE_DEG:.6f}"
    )
    return {
        "SERVICE": "WMS",
        "VERSION": "1.3.0",
        "REQUEST": "GetFeatureInfo",
        "LAYERS": flight.footprint_layer,
        "QUERY_LAYERS": flight.footprint_layer,
        "CRS": "EPSG:4326",
        "BBOX": bbox,
        "WIDTH": "101",
        "HEIGHT": "101",
        "I": "50",
        "J": "50",
        "INFO_FORMAT": "application/vnd.ogc.gml",
        "FEATURE_COUNT": "200",
    }


def _require_gml(content: bytes) -> None:
    if not content.lstrip().startswith(b"<?xml") or b"msGMLOutput" not in content[:2000]:
        raise FrameFootprintResponseError("la respuesta no es un GML de huellas")


def _text(feature: ET.Element, name: str) -> str:
    element = feature.find(name)
    if element is None or element.text is None or not element.text.strip():
        raise FrameFootprintResponseError(f"falta {name}")
    return element.text.strip()


def _bbox_25830(feature: ET.Element) -> tuple[float, float, float, float]:
    box = feature.find(f"{_GML}boundedBy/{_GML}Box")
    coordinates = box.find(f"{_GML}coordinates") if box is not None else None
    if box is None or coordinates is None or coordinates.text is None:
        raise FrameFootprintResponseError("falta gml:boundedBy")
    if box.get("srsName") != "EPSG:4326":
        raise FrameFootprintResponseError("gml:boundedBy no está en EPSG:4326")
    match = _COORDINATES_RE.fullmatch(coordinates.text.strip())
    if match is None:
        raise FrameFootprintResponseError("gml:coordinates")
    lon0, lat0, lon1, lat1 = (float(group) for group in match.groups())
    corners = [_FROM_WGS84.transform(lon, lat) for lon in (lon0, lon1) for lat in (lat0, lat1)]
    xs = [x for x, _ in corners]
    ys = [y for _, y in corners]
    return min(xs), min(ys), max(xs), max(ys)


def parse_footprints(content: bytes, flight: FrameFlight) -> tuple[FrameFootprint, ...]:
    """Huellas del GML de un vuelo, por lista blanca. `FrameFootprintResponseError` ante una
    forma inesperada; `InvalidFrameUrlError` si un `ruta_ftp` está fuera de la lista blanca."""
    _require_gml(content)
    try:
        root = ET.fromstring(content)
    except ET.ParseError as error:
        raise FrameFootprintResponseError("XML mal formado") from error
    footprints: list[FrameFootprint] = []
    for feature in root.iter():
        if not feature.tag.endswith("H_feature"):
            continue
        if _text(feature, "cod_vuelo") != flight.code:
            raise FrameFootprintResponseError("cod_vuelo distinto del vuelo pedido")
        download_url = _text(feature, "ruta_ftp")
        frame_server_path(flight, download_url)
        date_text = _text(feature, "fecha_fotograma")
        footprints.append(
            FrameFootprint(
                frame_code=_text(feature, "cod_fotograma_a"),
                flight_code=flight.code,
                date_text=date_text,
                year=frame_year(flight, date_text),
                download_url=download_url,
                bbox_25830=_bbox_25830(feature),
            )
        )
    return tuple(sorted(footprints, key=lambda f: f.frame_code))


class FototecaFootprintAdapter:
    """Implementa `FrameFootprintPort`."""

    def __init__(self, fetcher: CachedRawFetcher) -> None:
        self._fetcher = fetcher

    def footprints_at(
        self, flight: FrameFlight, point_25830: tuple[float, float]
    ) -> tuple[FrameFootprint, ...]:
        response = self._fetcher.fetch(
            WMS_URL, footprint_params(flight, point_25830), validate=_require_gml
        )
        return parse_footprints(response.content, flight)

"""Apoyo de los tests de la señal `vial_osm@1` (historia #1029): todo sintético.

Los tramos son los de `tests/fixtures/backoffice_indicios/generar.py` (28043); los viales se
construyen en métrico (EPSG:25830) respecto a un tramo y se pasan a (lon, lat) para servirlos
como respuestas de Overpass inventadas.
"""

import json
import math
import re
from datetime import date
from pathlib import Path
from typing import Any

from pyproj import Transformer

from parcel_intel.cli import main as cli
from tests.municipal_layer_fixtures import FakeIgnHttp

STAMP = "2026-12-25T10:00:00Z"
D1 = date(2026, 12, 25)
LonLat = tuple[float, float]
_TO_M = Transformer.from_crs(4326, 25830, always_xy=True)
_TO_LL = Transformer.from_crs(25830, 4326, always_xy=True)

TRAMO_A: list[LonLat] = [(-3.38, 40.1000), (-3.378, 40.1010)]  # el de ID_A del fixture
CLASSES = (
    "motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential",
    "service", "track",
)  # fmt: skip


def metric(points: list[LonLat]) -> list[tuple[float, float]]:
    return [(float(x), float(y)) for x, y in (_TO_M.transform(lon, lat) for lon, lat in points)]


def lonlat(points: list[tuple[float, float]]) -> list[LonLat]:
    return [(float(a), float(b)) for a, b in (_TO_LL.transform(x, y) for x, y in points)]


def parallel(line: list[LonLat], side_m: float, extend_m: float = 20.0) -> list[LonLat]:
    """Una recta paralela al tramo a `side_m` metros, más larga `extend_m` por cada lado."""
    (x1, y1), (x2, y2) = metric(line)
    length = math.hypot(x2 - x1, y2 - y1)
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    nx, ny = -uy, ux
    start = (x1 - ux * extend_m + nx * side_m, y1 - uy * extend_m + ny * side_m)
    end = (x2 + ux * extend_m + nx * side_m, y2 + uy * extend_m + ny * side_m)
    return lonlat([start, end])


def crossing(line: list[LonLat], angle_deg: float, half_m: float = 150.0) -> list[LonLat]:
    """Una recta que cruza el tramo por su punto medio con `angle_deg` (90 = perpendicular)."""
    (x1, y1), (x2, y2) = metric(line)
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    base = math.atan2(y2 - y1, x2 - x1) + math.radians(angle_deg)
    dx, dy = math.cos(base) * half_m, math.sin(base) * half_m
    return lonlat([(mx - dx, my - dy), (mx + dx, my + dy)])


def overpass_body(ways: list[list[LonLat]], stamp: str = STAMP) -> bytes:
    elements: list[dict[str, Any]] = []
    for position, way in enumerate(ways):
        lons, lats = [p[0] for p in way], [p[1] for p in way]
        elements.append(
            {
                "type": "way",
                "id": 9000 + position,
                "bounds": {
                    "minlat": min(lats),
                    "minlon": min(lons),
                    "maxlat": max(lats),
                    "maxlon": max(lons),
                },  # fmt: skip
                "geometry": [{"lat": lat, "lon": lon} for lon, lat in way],
            }
        )
    document = {
        "version": 0.6,
        "generator": "Overpass API (sintética)",
        "osm3s": {"timestamp_osm_base": stamp, "copyright": "ODbL"},
        "elements": elements,
    }
    return json.dumps(document).encode("utf-8")


class FakeOverpassByClass:
    """`http_get` inyectado: sirve las vías de la clase pedida (vacías si no hay)."""

    def __init__(self, ways_by_class: dict[str, list[list[LonLat]]]) -> None:
        self._ways = ways_by_class
        self.calls = 0

    def __call__(self, url: str, params: dict[str, str]) -> bytes:
        self.calls += 1
        match = re.search(r'"highway"[~=]"\^?\(?(\w+?)(?:\||\)|")', params["data"])
        assert match is not None
        return overpass_body(self._ways.get(match.group(1), []))


def populate_cache(
    cache: Path, ways_by_class: dict[str, list[list[LonLat]]], ine: str = "28043"
) -> None:
    """Deja en `cache` el límite del IGN y las nueve descargas, como `osm-viales-municipios`."""
    _, failed = cli.build_osm_road_download(
        cache,
        False,
        [ine],
        ign_http_get=FakeIgnHttp(),
        osm_http_get=FakeOverpassByClass(ways_by_class),
        today=lambda: D1,
        sleep=lambda _: None,
        monotonic=lambda: 0.0,
    )
    assert not failed

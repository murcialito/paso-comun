"""Ayudas para los tests de la descarga por campaña: COG sintéticos y items mínimos.

La tesela sintética tiene origen (400000, 4500000), 160 x 160 píxeles de 10 m (1 600 m) y SCL de
80 x 80 píxeles de 20 m. Todos los COG se sirven desde memoria, sin red.
"""

import copy
import io
import json
from collections.abc import Mapping
from typing import Any

import numpy as np
import tifffile

from tests.adapters.sentinel2.helpers import FIXTURES_DIR

ORIGIN_X = 400000.0
ORIGIN_Y = 4500000.0
TILE_PX = 160
# Ventana de 160 x 200 m (16 x 20 píxeles de 10 m, 8 x 10 de SCL) dentro de la tesela.
WINDOW = (400320.0, 4499000.0, 400480.0, 4499200.0)
HREF = "https://sentinel-cogs.test/{scene}/{band}.tif"


def make_cog(array: np.ndarray) -> bytes:
    buffer = io.BytesIO()
    tifffile.imwrite(buffer, array, tile=(16, 16))
    return buffer.getvalue()


class FakeCogServer:
    """Sirve COG sintéticos por rango y cuenta las peticiones por URL."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.range_calls: list[str] = []
        self.failing: dict[str, int] = {}  # url -> intentos que fallan antes de responder

    def add(self, url: str, array: np.ndarray) -> None:
        self.files[url] = make_cog(array)

    def content_length(self, url: str) -> int:
        return len(self.files[url])

    def ranged_get(self, url: str, start: int, length: int) -> bytes:
        self.range_calls.append(url)
        if self.failing.get(url, 0) > 0:
            self.failing[url] -= 1
            raise OSError("fallo simulado")
        return self.files[url][start : start + length]


def item(
    scene_id: str,
    day: str = "2026-04-04",
    *,
    grid: str = "MGRS-30TVK",
    baseline: str = "05.12",
    cloud: float = 1.0,
    origin: tuple[float, float] = (ORIGIN_X, ORIGIN_Y),
    px: int = TILE_PX,
) -> dict[str, Any]:
    c, f = origin

    def band(name: str, res: int, dtype: str) -> dict[str, Any]:
        raster: dict[str, Any] = {"nodata": 0, "data_type": dtype, "spatial_resolution": res}
        if name != "scl":
            raster.update({"scale": 0.0001, "offset": -0.1})
        return {
            "href": HREF.format(scene=scene_id, band=name),
            "proj:shape": [px * 10 // res, px * 10 // res],
            "proj:transform": [res, 0, c, 0, -res, f],
            "raster:bands": [raster],
        }

    return {
        "id": scene_id,
        "properties": {
            "datetime": f"{day}T11:10:05.684000Z",
            "eo:cloud_cover": cloud,
            "s2:product_type": "S2MSI2A",
            "s2:processing_baseline": baseline,
            "proj:epsg": 32630,
            "grid:code": grid,
            "earthsearch:boa_offset_applied": True,
        },
        "assets": {
            "red": band("red", 10, "uint16"),
            "nir": band("nir", 10, "uint16"),
            "scl": band("scl", 20, "uint8"),
        },
    }


def serve_scene(
    server: FakeCogServer,
    scene_id: str,
    *,
    scl: np.ndarray | None = None,
    red: np.ndarray | None = None,
    nir: np.ndarray | None = None,
) -> None:
    px = TILE_PX
    server.add(
        HREF.format(scene=scene_id, band="scl"),
        scl if scl is not None else np.full((px // 2, px // 2), 4, dtype=np.uint8),
    )
    server.add(
        HREF.format(scene=scene_id, band="red"),
        red if red is not None else np.full((px, px), 2000, dtype=np.uint16),
    )
    server.add(
        HREF.format(scene=scene_id, band="nir"),
        nir if nir is not None else np.full((px, px), 4000, dtype=np.uint16),
    )


def page(items: list[dict[str, Any]], next_body: dict[str, Any] | None = None) -> dict[str, Any]:
    links: list[dict[str, Any]] = [{"rel": "root", "href": "https://example.test"}]
    if next_body is not None:
        links.append({"rel": "next", "method": "POST", "body": next_body})
    return {"type": "FeatureCollection", "features": items, "links": links}


class PagedPoster:
    """`JsonPoster` que devuelve las páginas en orden y guarda los cuerpos recibidos."""

    def __init__(self, pages: list[dict[str, Any]]) -> None:
        self._pages = pages
        self.bodies: list[dict[str, object]] = []

    def __call__(self, url: str, json_body: dict[str, object]) -> dict[str, object]:
        self.bodies.append(json_body)
        return self._pages[len(self.bodies) - 1]


def recorded_item() -> dict[str, Any]:
    """El item real grabado (tesela 30TVK) de `stac_search_una_escena.json`."""
    data = json.loads((FIXTURES_DIR / "stac_search_una_escena.json").read_text())
    return copy.deepcopy(data["features"][0])


def mutate(base: Mapping[str, Any], path: str, value: Any) -> dict[str, Any]:
    """Copia de `base` con `value` en `path` (claves separadas por «/»; `None` borra la clave)."""
    result = copy.deepcopy(dict(base))
    node: Any = result
    *parents, last = path.split("/")
    for key in parents:
        node = node[int(key)] if isinstance(node, list) else node[key]
    if value is None:
        del node[last]
    else:
        node[last] = value
    return result

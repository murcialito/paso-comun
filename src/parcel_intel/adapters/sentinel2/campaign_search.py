"""Búsqueda STAC por campaña, validación del item y elección de tesela (ADR 0165, #953).

Todo es función pura salvo `search_campaign` (que usa el seam `JsonPoster`): la caché guarda las
páginas tal cual y el lector vuelve a ejecutar `select_scenes` sobre ellas sin red.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from pyproj import Transformer

from parcel_intel.adapters.sentinel2.client import COLLECTION, STAC_SEARCH_URL, JsonPoster
from parcel_intel.domain.geometry import BBox
from parcel_intel.domain.sentinel_ndvi_signal import Campaign
from parcel_intel.ports.sentinel_ndvi import SentinelNdviUnavailableError

SEARCH_LIMIT = 100
MAX_PAGES = 200
MAX_CLOUD_COVER = 90.0
"""`eo:cloud_cover` solo prefiltra la descarga; nunca decide la validez de un píxel (CA4)."""
WINDOW_MARGIN_M = 200.0
WINDOW_STEP_M = 20.0
MIN_BASELINE = (4, 0)
MAX_CRS_SHIFT_M = 1.0

LICENSE = (
    "Access to Sentinel data is free, full and open for the broad Regional, National, European "
    "and International user community (Registry of Open Data on AWS, sentinel-2-l2a-cogs, leída "
    "el 2026-12-24); aviso legal de la Comisión Europea sobre datos Sentinel"
)
ATTRIBUTION = (
    "Contains modified Copernicus Sentinel data. Sentinel-2 Cloud-Optimized GeoTIFFs was "
    "accessed on {date} from https://registry.opendata.aws/sentinel-2-l2a-cogs."
)

RASTER_BANDS = ("red", "nir")


@dataclass(frozen=True)
class BandSpec:
    href: str
    transform: tuple[float, float, float, float, float, float]
    nodata: float
    scale: float
    offset: float | None


@dataclass(frozen=True)
class SceneItem:
    """Item STAC ya validado (CA12)."""

    scene_id: str
    scene_date: date
    baseline: tuple[int, int]
    grid_code: str
    cloud_cover: float
    tile_bounds: BBox  # EPSG:32630
    red: BandSpec
    nir: BandSpec
    scl: BandSpec
    properties: Mapping[str, object]  # las propiedades validadas, para el sidecar


@dataclass(frozen=True)
class Rejection:
    scene_id: str
    reason: str


@dataclass(frozen=True)
class Selection:
    scenes: tuple[SceneItem, ...]
    rejected: tuple[Rejection, ...]


def window_for(bbox: BBox) -> BBox:
    """Caja del municipio ampliada 200 m y redondeada hacia fuera a múltiplos de 20 m."""
    minx, miny, maxx, maxy = bbox
    step = WINDOW_STEP_M
    return (
        math.floor((minx - WINDOW_MARGIN_M) / step) * step,
        math.floor((miny - WINDOW_MARGIN_M) / step) * step,
        math.ceil((maxx + WINDOW_MARGIN_M) / step) * step,
        math.ceil((maxy + WINDOW_MARGIN_M) / step) * step,
    )


def window_to_wgs84(window: BBox) -> tuple[float, float, float, float]:
    transformer = Transformer.from_crs(25830, 4326, always_xy=True)
    minx, miny, maxx, maxy = window
    corners = [
        transformer.transform(x, y)
        for x, y in ((minx, miny), (minx, maxy), (maxx, miny), (maxx, maxy))
    ]
    lons = [c[0] for c in corners]
    lats = [c[1] for c in corners]
    return (min(lons), min(lats), max(lons), max(lats))


def crs_shift_m(window: BBox) -> float:
    """Desplazamiento máximo de las esquinas de la ventana entre EPSG:25830 y EPSG:32630."""
    transformer = Transformer.from_crs(25830, 32630, always_xy=True)
    minx, miny, maxx, maxy = window
    shift = 0.0
    for x, y in ((minx, miny), (minx, maxy), (maxx, miny), (maxx, maxy)):
        tx, ty = transformer.transform(x, y)
        shift = max(shift, math.hypot(tx - x, ty - y))
    return shift


def search_campaign(
    poster: JsonPoster, window: BBox, campaign: Campaign
) -> list[dict[str, object]]:
    """Busca las escenas de la campaña sobre la ventana siguiendo `links[rel=next].body`.
    Devuelve cada petición y cada página tal cual: `[{"peticion": body, "respuesta": page}]`."""
    body: dict[str, object] = {
        "collections": [COLLECTION],
        "bbox": list(window_to_wgs84(window)),
        "datetime": (
            f"{campaign.start.isoformat()}T00:00:00Z/{campaign.end.isoformat()}T23:59:59Z"
        ),
        "limit": SEARCH_LIMIT,
    }
    pages: list[dict[str, object]] = []
    for _ in range(MAX_PAGES):
        response = poster(STAC_SEARCH_URL, body)
        pages.append({"peticion": body, "respuesta": response})
        next_body = _next_body(response)
        if next_body is None:
            return pages
        body = next_body
    raise RuntimeError(f"la búsqueda STAC supera {MAX_PAGES} páginas")


def _next_body(response: Mapping[str, Any]) -> dict[str, object] | None:
    for link in response.get("links", []):
        if link.get("rel") == "next":
            body = link.get("body")
            if not isinstance(body, dict):
                raise RuntimeError("el enlace `next` de la búsqueda STAC no trae cuerpo")
            return dict(body)
    return None


def _parse_baseline(value: object) -> tuple[int, int] | None:
    try:
        major, minor = str(value).split(".")
        return int(major), int(minor)
    except ValueError:
        return None


def _band_spec(asset: Mapping[str, Any], with_raster: bool) -> BandSpec | None:
    transform = asset.get("proj:transform")
    if not isinstance(transform, list) or len(transform) != 6:
        return None
    raster = asset.get("raster:bands")
    nodata = scale = 0.0
    offset: float | None = None
    if with_raster:
        if not isinstance(raster, list) or not raster:
            return None
        info = raster[0]
        if not all(key in info for key in ("nodata", "scale", "offset")):
            return None
        nodata, scale, offset = float(info["nodata"]), float(info["scale"]), float(info["offset"])
    elif isinstance(raster, list) and raster and "nodata" in raster[0]:
        nodata = float(raster[0]["nodata"])
    return BandSpec(
        href=str(asset["href"]),
        transform=tuple(float(v) for v in transform),  # type: ignore[arg-type]
        nodata=nodata,
        scale=scale,
        offset=offset,
    )


def validate_item(item: Mapping[str, Any]) -> SceneItem | Rejection:
    """CA12: L2A, línea base >= 04.00, huso 30, rejillas alineadas (`red`/`nir` a 10 m, `scl` a
    20 m, mismo origen múltiplo de 20), `raster:bands` con `nodata`/`scale`/`offset` y
    `earthsearch:boa_offset_applied` verdadero (los DN ya llevan el desplazamiento, CA13: la
    reflectancia es DN/10 000 sin aplicar el `offset` del item)."""
    scene_id = str(item.get("id", "?"))

    def reject(reason: str) -> Rejection:
        return Rejection(scene_id, reason)

    props = item.get("properties", {})
    assets = item.get("assets", {})
    if props.get("s2:product_type") != "S2MSI2A":
        return reject("no_es_l2a")
    baseline = _parse_baseline(props.get("s2:processing_baseline"))
    if baseline is None or baseline < MIN_BASELINE:
        return reject("linea_base_anterior_a_04.00")
    if props.get("proj:epsg") != 32630:
        return reject("epsg_distinto_de_32630")
    if props.get("earthsearch:boa_offset_applied") is not True:
        return reject("boa_offset_no_aplicado")
    if not all(name in assets for name in ("red", "nir", "scl")):
        return reject("faltan_assets")
    red = _band_spec(assets["red"], True)
    nir = _band_spec(assets["nir"], True)
    scl = _band_spec(assets["scl"], False)
    if red is None or nir is None or scl is None:
        return reject("raster_bands_incompleto")
    for spec in (red, nir):
        a, b, c, d, e, f = spec.transform
        if (a, b, d, e) != (10, 0, 0, -10):
            return reject("rejilla_no_alineada")
        if (c % 20, f % 20) != (0, 0):
            return reject("rejilla_no_alineada")
    a, b, c, d, e, f = scl.transform
    if (a, b, d, e) != (20, 0, 0, -20) or (c, f) != red.transform[2::3]:
        return reject("rejilla_no_alineada")
    shape = assets["red"].get("proj:shape")
    if not (isinstance(shape, list) and len(shape) == 2):
        return reject("raster_bands_incompleto")
    height, width = int(shape[0]), int(shape[1])
    rc, rf = red.transform[2], red.transform[5]
    try:
        scene_date = datetime.fromisoformat(str(props["datetime"]).replace("Z", "+00:00")).date()
        cloud = float(props["eo:cloud_cover"])
    except (KeyError, ValueError):
        return reject("propiedades_incompletas")
    return SceneItem(
        scene_id=scene_id,
        scene_date=scene_date,
        baseline=baseline,
        grid_code=str(props.get("grid:code", "")),
        cloud_cover=cloud,
        tile_bounds=(rc, rf - 10 * height, rc + 10 * width, rf),
        red=red,
        nir=nir,
        scl=scl,
        properties={
            key: props[key]
            for key in (
                "datetime",
                "eo:cloud_cover",
                "s2:product_type",
                "s2:processing_baseline",
                "proj:epsg",
                "grid:code",
                "earthsearch:boa_offset_applied",
            )
            if key in props
        },
    )


def items_from_pages(pages: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Items de todas las páginas, sin repetir `id` (la primera aparición manda)."""
    seen: dict[str, Mapping[str, Any]] = {}
    for page in pages:
        for feature in page["respuesta"].get("features", []):
            seen.setdefault(str(feature.get("id")), feature)
    return list(seen.values())


def _covers(bounds: BBox, window: BBox) -> bool:
    return (
        bounds[0] <= window[0]
        and bounds[1] <= window[1]
        and bounds[2] >= window[2]
        and bounds[3] >= window[3]
    )


def select_scenes(items: Sequence[Mapping[str, Any]], window: BBox) -> Selection:
    """CA11/CA12. Omite las escenas con `eo:cloud_cover` > 90 (prefiltro), valida cada item,
    se queda con la tesela de `grid:code` menor que cubre entera la ventana y, por fecha, con el
    reprocesado de línea base mayor (a igualdad, `id` mayor). Sin tesela:
    `SentinelNdviUnavailableError("sin_tesela")`."""
    if crs_shift_m(window) >= MAX_CRS_SHIFT_M:
        raise SentinelNdviUnavailableError("sin_tesela")
    valid: list[SceneItem] = []
    rejected: list[Rejection] = []
    for item in items:
        cloud = item.get("properties", {}).get("eo:cloud_cover")
        if isinstance(cloud, int | float) and cloud > MAX_CLOUD_COVER:
            continue
        result = validate_item(item)
        if isinstance(result, Rejection):
            rejected.append(result)
        else:
            valid.append(result)
    covering = [s for s in valid if _covers(s.tile_bounds, window)]
    if not covering:
        raise SentinelNdviUnavailableError("sin_tesela")
    grid = min(s.grid_code for s in covering)
    best: dict[date, SceneItem] = {}
    for scene in covering:
        if scene.grid_code != grid:
            continue
        current = best.get(scene.scene_date)
        if current is None or (scene.baseline, scene.scene_id) > (
            current.baseline,
            current.scene_id,
        ):
            best[scene.scene_date] = scene
    scenes = tuple(sorted(best.values(), key=lambda s: (s.scene_date, s.scene_id)))
    return Selection(scenes, tuple(sorted(rejected, key=lambda r: r.scene_id)))

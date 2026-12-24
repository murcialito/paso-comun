"""Descarga local por municipio y campaña a la caché cruda (ADR 0165, #953).

Una ventana por municipio, escena y banda; SCL primero (con < 2 % de píxeles 4/5 solo se cachea
SCL); 3 intentos por banda; tope de disco; nunca se pide una banda de una escena ya cacheada.
Un fallo es un fallo, nunca un cero.
"""

import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import numpy as np

from parcel_intel.adapters.sentinel2.campaign_cache import (
    STATE_COMPLETE,
    STATE_NO_VALID_PIXELS,
    CampaignCache,
)
from parcel_intel.adapters.sentinel2.campaign_search import (
    ATTRIBUTION,
    LICENSE,
    BandSpec,
    SceneItem,
    items_from_pages,
    search_campaign,
    select_scenes,
    window_for,
)
from parcel_intel.adapters.sentinel2.client import (
    STAC_SEARCH_URL,
    ContentLengthGetter,
    JsonPoster,
    RangedHttpGetter,
)
from parcel_intel.adapters.sentinel2.raster import open_band, read_pixel_window
from parcel_intel.domain.geometry import BBox
from parcel_intel.domain.sentinel_ndvi_signal import Campaign
from parcel_intel.ports.sentinel_ndvi import SentinelNdviUnavailableError

MIN_VALID_SCL_FRACTION = 0.02
ATTEMPTS = 3
RETRY_PAUSE_S = 10.0
TILE_MEMORY_BYTES = 512 * 1024 * 1024
VALID_SCL = (4, 5)


class TileMemory:
    """Memoriza las lecturas por rango (URL, inicio, longitud) durante la ejecución, con un LRU
    por bytes: varios municipios de la misma tesela comparten descargas."""

    def __init__(
        self,
        ranged_get: RangedHttpGetter,
        content_length: ContentLengthGetter,
        budget_bytes: int = TILE_MEMORY_BYTES,
    ) -> None:
        self._ranged_get = ranged_get
        self._content_length = content_length
        self._budget = budget_bytes
        self._used = 0
        self._ranges: OrderedDict[tuple[str, int, int], bytes] = OrderedDict()
        self._sizes: dict[str, int] = {}

    def ranged_get(self, url: str, start: int, length: int) -> bytes:
        key = (url, start, length)
        if key in self._ranges:
            self._ranges.move_to_end(key)
            return self._ranges[key]
        data = self._ranged_get(url, start, length)
        self._ranges[key] = data
        self._used += len(data)
        while self._used > self._budget and len(self._ranges) > 1:
            _, evicted = self._ranges.popitem(last=False)
            self._used -= len(evicted)
        return data

    def content_length(self, url: str) -> int:
        if url not in self._sizes:
            self._sizes[url] = self._content_length(url)
        return self._sizes[url]


@dataclass(frozen=True)
class SceneOutcome:
    scene_id: str
    state: str  # descargada | sin_pixeles_validos | ya_cacheada | fallo | omitida_por_tope
    detail: str = ""


@dataclass
class MunicipalityDownload:
    municipality_code: str
    searched: int = 0
    outcomes: list[SceneOutcome] = field(default_factory=list)
    rejected: list[tuple[str, str]] = field(default_factory=list)
    error: str | None = None  # p. ej. «sin tesela que cubra el municipio»
    cap_reached: bool = False

    def count(self, state: str) -> int:
        return sum(1 for o in self.outcomes if o.state == state)

    @property
    def failures(self) -> int:
        return self.count("fallo") + len(self.rejected)


class CampaignDownloader:
    def __init__(
        self,
        poster: JsonPoster,
        ranged_get: RangedHttpGetter,
        content_length: ContentLengthGetter,
        cache: CampaignCache,
        today: Callable[[], date],
        cap_bytes: int,
        sleep: Callable[[float], None] = time.sleep,
        tile_memory_bytes: int = TILE_MEMORY_BYTES,
    ) -> None:
        self._poster = poster
        self._tiles = TileMemory(ranged_get, content_length, tile_memory_bytes)
        self._cache = cache
        self._today = today
        self._cap_bytes = cap_bytes
        self._sleep = sleep

    def download(
        self, municipality_code: str, bbox: BBox, campaign: Campaign
    ) -> MunicipalityDownload:
        """`bbox`: caja del límite municipal en EPSG:25830."""
        result = MunicipalityDownload(municipality_code)
        window = window_for(bbox)
        payload = self._search(municipality_code, window, campaign)
        try:
            selection = select_scenes(items_from_pages(payload["paginas"]), window)
        except SentinelNdviUnavailableError:
            result.error = "sin tesela que cubra el municipio"
            return result
        result.rejected = [(r.scene_id, r.reason) for r in selection.rejected]
        result.searched = len(selection.scenes) + len(selection.rejected)
        for item in selection.scenes:
            if self._cache.sidecar(item.scene_id, municipality_code) is not None:
                result.outcomes.append(SceneOutcome(item.scene_id, "ya_cacheada"))
                continue
            if self._cache.size_bytes() >= self._cap_bytes:
                result.cap_reached = True
                result.outcomes.append(SceneOutcome(item.scene_id, "omitida_por_tope"))
                continue
            result.outcomes.append(self._download_scene(item, municipality_code, window))
        return result

    def _search(self, municipality_code: str, window: BBox, campaign: Campaign) -> dict[str, Any]:
        today = self._today()
        found = self._cache.latest_search(municipality_code, campaign.year)
        if found is not None and found[0] == today:
            return found[1]
        pages = search_campaign(self._poster, window, campaign)
        payload: dict[str, Any] = {
            "municipio": municipality_code,
            "campana": campaign.year,
            "consulta": today.isoformat(),
            "url": STAC_SEARCH_URL,
            "licencia": LICENSE,
            "ventana": list(window),
            "paginas": pages,
        }
        self._cache.write_search(municipality_code, campaign.year, today, payload)
        return payload

    def _download_scene(self, item: SceneItem, ine: str, window: BBox) -> SceneOutcome:
        try:
            scl, scl_origin = self._read_band(item.scl, window)
        except Exception as error:  # noqa: BLE001 - cualquier fallo de lectura es un fallo
            return SceneOutcome(item.scene_id, "fallo", f"scl: {type(error).__name__}")
        valid_fraction = float(np.isin(scl, VALID_SCL).mean())
        arrays: dict[str, np.ndarray] = {"scl": scl}
        origins = {"scl": scl_origin}
        state = STATE_NO_VALID_PIXELS
        if valid_fraction >= MIN_VALID_SCL_FRACTION:
            state = STATE_COMPLETE
            for name, spec in (("red", item.red), ("nir", item.nir)):
                try:
                    arrays[name], origins[name] = self._read_band(spec, window)
                except Exception as error:  # noqa: BLE001
                    return SceneOutcome(item.scene_id, "fallo", f"{name}: {type(error).__name__}")
        specs = {"scl": item.scl, "red": item.red, "nir": item.nir}
        today = self._today()
        sidecar: dict[str, Any] = {
            "scene_id": item.scene_id,
            "municipio": ine,
            "estado": state,
            "fraccion_valida_scl": round(valid_fraction, 6),
            "fecha_escena": item.scene_date.isoformat(),
            "propiedades": dict(item.properties),
            "ventana": list(window),
            "descarga": today.isoformat(),
            "licencia": LICENSE,
            "atribucion": ATTRIBUTION.format(date=today.isoformat()),
            "reflectancia": "DN * scale, sin aplicar el offset del item (boa_offset_applied)",
            "bandas": {
                name: {
                    "href": specs[name].href,
                    "proj:transform": list(specs[name].transform),
                    "origen": list(origins[name]),
                    "forma": list(arrays[name].shape),
                    "nodata": specs[name].nodata,
                    "scale": specs[name].scale,
                    "offset": specs[name].offset,
                }
                for name in arrays
            },
        }
        self._cache.write_scene(item.scene_id, ine, arrays, sidecar)
        return SceneOutcome(
            item.scene_id, "sin_pixeles_validos" if state == STATE_NO_VALID_PIXELS else "descargada"
        )

    def _read_band(self, spec: BandSpec, window: BBox) -> tuple[np.ndarray, tuple[int, int]]:
        last: Exception | None = None
        for attempt in range(ATTEMPTS):
            if attempt:
                self._sleep(RETRY_PAUSE_S)
            try:
                return self._read_window(spec, window)
            except Exception as error:  # noqa: BLE001 - se reintenta y se propaga el último
                last = error
        assert last is not None
        raise last

    def _read_window(self, spec: BandSpec, window: BBox) -> tuple[np.ndarray, tuple[int, int]]:
        a, _b, c, _d, _e, f = spec.transform
        res = abs(a)
        wx0, wy0, wx1, wy1 = window
        col0, row0 = round((wx0 - c) / res), round((f - wy1) / res)
        n_cols, n_rows = round((wx1 - wx0) / res), round((wy1 - wy0) / res)
        tiff = open_band(spec.href, self._tiles.ranged_get, self._tiles.content_length)
        try:
            array, origin = read_pixel_window(
                tiff, col0, row0, col0 + n_cols - 1, row0 + n_rows - 1
            )
        finally:
            tiff.close()
        if origin != (col0, row0) or array.shape != (n_rows, n_cols):
            raise ValueError("la ventana cae fuera del raster")
        dtype = (
            np.uint8 if spec.offset is None else np.uint16
        )
        return array.astype(dtype), origin

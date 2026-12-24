"""Lector de la caché de Sentinel-2: implementa `SentinelNdviScenesPort` sin red (ADR 0165).

No recibe seams HTTP: solo lee `CampaignCache`. Reflectancia = DN · scale **sin** el `offset` del
item (los items con `boa_offset_applied` ya traen el desplazamiento aplicado, ver CA13); el
cociente NDVI no depende de `scale`, que se aplica por claridad.
"""

from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from parcel_intel.adapters.sentinel2.campaign_cache import STATE_NO_VALID_PIXELS, CampaignCache
from parcel_intel.adapters.sentinel2.campaign_search import (
    items_from_pages,
    select_scenes,
)
from parcel_intel.adapters.sentinel2.client import STAC_SEARCH_URL
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.sentinel_ndvi_signal import (
    PIXEL_SIZE_M,
    Campaign,
    NdviCampaignIndex,
    NdviSceneRef,
    PixelKey,
)
from parcel_intel.ports.sentinel_ndvi import SentinelNdviCacheError, SentinelNdviUnavailableError

SOURCE = "sentinel-2-l2a"
VALID_SCL_CLASSES = (4, 5)
SCL_PIXEL_M = 20.0


class CachedSentinelNdviScenes:
    def __init__(self, raw_dir: Path) -> None:
        """`raw_dir` es la raíz de la caché cruda (`data/raw`); la de Sentinel-2 es `sentinel2/`."""
        self._cache = CampaignCache(raw_dir / "sentinel2")

    def campaign_scenes(self, municipality_code: str, campaign: Campaign) -> NdviCampaignIndex:
        found = self._cache.latest_search(municipality_code, campaign.year)
        if found is None:
            raise SentinelNdviUnavailableError("sin_cache_sentinel")
        day, payload = found
        try:
            window = tuple(float(v) for v in payload["ventana"])
            pages = payload["paginas"]
        except (KeyError, TypeError, ValueError) as error:
            raise SentinelNdviCacheError("búsqueda cacheada sin ventana o sin páginas") from error
        selection = select_scenes(items_from_pages(pages), window)  # type: ignore[arg-type]
        refs: list[NdviSceneRef] = []
        failed = len(selection.rejected)
        for item in selection.scenes:
            sidecar = self._cache.sidecar(item.scene_id, municipality_code)
            if sidecar is None:
                failed += 1
                continue
            refs.append(
                NdviSceneRef(
                    scene_id=item.scene_id,
                    scene_date=item.scene_date,
                    municipality_code=municipality_code,
                    provenance=Provenance(
                        source=SOURCE,
                        url=str(sidecar["bandas"]["red"]["href"])
                        if "red" in sidecar["bandas"]
                        else str(sidecar["bandas"]["scl"]["href"]),
                        retrieved_at=date.fromisoformat(sidecar["descarga"]),
                        license=str(sidecar["licencia"]),
                    ),
                )
            )
        refs.sort(key=lambda r: (r.scene_date, r.scene_id))
        return NdviCampaignIndex(
            municipality_code=municipality_code,
            campaign=campaign,
            window=window,  # type: ignore[arg-type]
            scenes=tuple(refs),
            searched=len(selection.scenes) + len(selection.rejected),
            failed=failed,
            search_provenance=Provenance(
                source=SOURCE,
                url=str(payload.get("url", STAC_SEARCH_URL)),
                retrieved_at=day,
                license=str(payload.get("licencia")) if payload.get("licencia") else None,
            ),
        )

    def scene_values(
        self, scene: NdviSceneRef, pixels: frozenset[PixelKey]
    ) -> Mapping[PixelKey, float]:
        sidecar = self._cache.sidecar(scene.scene_id, scene.municipality_code)
        if sidecar is None:
            raise SentinelNdviCacheError(f"escena sin sidecar: {scene.scene_id}")
        if sidecar["estado"] == STATE_NO_VALID_PIXELS:
            return {}
        if not pixels:
            return {}
        window = [float(v) for v in sidecar["ventana"]]
        scl = self._cache.read_band(scene.scene_id, scene.municipality_code, "scl")
        red = self._cache.read_band(scene.scene_id, scene.municipality_code, "red")
        nir = self._cache.read_band(scene.scene_id, scene.municipality_code, "nir")
        return _ndvi_values(sidecar["bandas"], window, scl, red, nir, pixels)


def _ndvi_values(
    bands: Mapping[str, Any],
    window: list[float],
    scl: np.ndarray,
    red: np.ndarray,
    nir: np.ndarray,
    pixels: frozenset[PixelKey],
) -> dict[PixelKey, float]:
    wx0, _wy0, _wx1, wy1 = window
    keys = list(pixels)
    ij = np.array(keys, dtype=np.int64)
    i, j = ij[:, 0], ij[:, 1]
    col = i - int(wx0 // PIXEL_SIZE_M)
    row = int(wy1 // PIXEL_SIZE_M) - j - 1
    inside = (col >= 0) & (col < red.shape[1]) & (row >= 0) & (row < red.shape[0])
    scl_col = np.floor((PIXEL_SIZE_M * i + PIXEL_SIZE_M / 2 - wx0) / SCL_PIXEL_M).astype(np.int64)
    scl_row = np.floor((wy1 - (PIXEL_SIZE_M * j + PIXEL_SIZE_M / 2)) / SCL_PIXEL_M).astype(np.int64)
    inside &= (scl_col >= 0) & (scl_col < scl.shape[1]) & (scl_row >= 0) & (scl_row < scl.shape[0])
    col, row = np.where(inside, col, 0), np.where(inside, row, 0)
    scl_col, scl_row = np.where(inside, scl_col, 0), np.where(inside, scl_row, 0)
    scl_values = scl[scl_row, scl_col]
    red_dn = red[row, col].astype(np.float64)
    nir_dn = nir[row, col].astype(np.float64)
    red_nodata = float(bands["red"]["nodata"])
    nir_nodata = float(bands["nir"]["nodata"])
    valid = (
        inside
        & np.isin(scl_values, VALID_SCL_CLASSES)
        & (red_dn != red_nodata)
        & (nir_dn != nir_nodata)
    )
    red_refl = red_dn * float(bands["red"]["scale"])
    nir_refl = nir_dn * float(bands["nir"]["scale"])
    denominator = nir_refl + red_refl
    valid &= denominator > 0
    safe = np.where(valid, denominator, 1.0)
    ndvi = (nir_refl - red_refl) / safe
    return {keys[k]: float(ndvi[k]) for k in np.nonzero(valid)[0]}

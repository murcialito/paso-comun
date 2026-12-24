"""Tipos de la señal interna de NDVI de Sentinel-2 por campaña (ADR 0165, historia #949).

La hija #953 solo crea lo que necesita la descarga y el lector de la caché; las hijas #954 y
#955 amplían este módulo con la señal por tramo. Solo stdlib.
"""

from dataclasses import dataclass
from datetime import date

from parcel_intel.domain.geometry import BBox
from parcel_intel.domain.provenance import Provenance

SENTINEL_NDVI_METHOD = "sentinel_ndvi@1"

PIXEL_SIZE_M = 10.0

PixelKey = tuple[int, int]
"""`(i, j)`: el cuadrado `[10i, 10i+10) x [10j, 10j+10)` en EPSG:25830. Rejilla global alineada
con la de Sentinel-2 del huso 30 (orígenes de tesela múltiplos de 20 m)."""


@dataclass(frozen=True)
class Campaign:
    """Campaña agrícola: del 1 de octubre del año anterior al 30 de septiembre de `year`."""

    year: int

    @property
    def start(self) -> date:
        return date(self.year - 1, 10, 1)

    @property
    def end(self) -> date:
        return date(self.year, 9, 30)


@dataclass(frozen=True)
class NdviSceneRef:
    scene_id: str
    scene_date: date
    municipality_code: str
    provenance: Provenance  # URL del COG `red`, fecha de descarga y licencia


@dataclass(frozen=True)
class NdviCampaignIndex:
    municipality_code: str
    campaign: Campaign
    window: BBox  # EPSG:25830, la caja cacheada
    scenes: tuple[NdviSceneRef, ...]  # por (fecha, scene_id); incluye las `sin_pixeles_validos`
    searched: int  # items tras deduplicar
    failed: int  # buscados sin caché completa: fallo, nunca cero
    search_provenance: Provenance

from collections.abc import Mapping
from typing import Protocol

from parcel_intel.domain.sentinel_ndvi_signal import (
    Campaign,
    NdviCampaignIndex,
    NdviSceneRef,
    PixelKey,
)


class SentinelNdviUnavailableError(Exception):
    """No hay escenas utilizables: `sin_cache_sentinel` (sin búsqueda cacheada) o `sin_tesela`
    (ninguna tesela cubre la ventana). Nunca se traduce en «cero escenas»."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class SentinelNdviCacheError(Exception):
    """Fichero de la caché roto, ausente o con un sha256 que no casa con su sidecar."""


class SentinelNdviScenesPort(Protocol):
    """Capacidad: escenas NDVI de Sentinel-2 de un municipio y una campaña, ya enmascaradas."""

    def campaign_scenes(self, municipality_code: str, campaign: Campaign) -> NdviCampaignIndex:
        """Solo lee la caché. Sin búsqueda cacheada o sin tesela que cubra la ventana:
        `SentinelNdviUnavailableError(reason)` con reason en {"sin_cache_sentinel", "sin_tesela"}.
        """
        ...

    def scene_values(
        self, scene: NdviSceneRef, pixels: frozenset[PixelKey]
    ) -> Mapping[PixelKey, float]:
        """NDVI de los píxeles pedidos que son válidos (SCL 4/5, ni `red` ni `nir` nodata,
        denominador > 0). Un píxel ausente no es válido. Una escena `sin_pixeles_validos`
        devuelve `{}`. Fichero roto o con sha256 distinto: `SentinelNdviCacheError`."""
        ...

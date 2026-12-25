from collections.abc import Mapping, Sequence
from typing import Protocol

from parcel_intel.domain.geometry import Geometry, Line
from parcel_intel.domain.sentinel_ndvi_signal import (
    Campaign,
    MunicipalNdviReport,
    NdviCampaignIndex,
    NdviSceneRef,
    PixelKey,
    StretchFootprint,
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


class StretchFootprintPort(Protocol):
    """Capacidad: píxeles puros de la franja de un tramo y de sus colindantes. Es un port porque
    la intersección, el buffer y el «cuadrado dentro del polígono» exactos no se reimplementan
    en el dominio (lecciones 0001-0002, ADR 0087)."""

    def footprint(
        self,
        stretch: Line,
        route_strip: Sequence[Geometry],
        all_strips: Sequence[Geometry],
        parcels: Sequence[Geometry],
    ) -> StretchFootprint:
        """Todo en EPSG:25830 (otro srid: `ValueError`). Franja del tramo = unión(route_strip)
        ∩ buffer(stretch, CORRIDOR_M, extremos planos). Colindantes = unión(parcelas que tocan
        la franja a <= TOUCH_M) ∩ buffer(franja, EXCLUSION_M + NEIGHBOUR_BAND_M) −
        buffer(unión(all_strips), EXCLUSION_M). Píxel puro = su cuadrado de 10 m cubierto por la
        región."""
        ...


class SentinelNdviFileError(Exception):
    """Fichero interno de la señal ilegible o con una forma no admitida."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"{path}: {detail}")
        self.path = path
        self.detail = detail


class SentinelNdviSignalSink(Protocol):
    """Capacidad: guardar el informe INTERNO de la señal de NDVI de un municipio (ADR 0165).
    Nunca se publica."""

    def write(self, report: MunicipalNdviReport) -> None: ...


class SentinelNdviSignalSource(Protocol):
    """Capacidad: leer el informe INTERNO de la señal (lo usará la medición de #955)."""

    def get_report(self, municipality_code: str) -> MunicipalNdviReport | None:
        """`None` si no hay fichero; ilegible o fuera de forma: `SentinelNdviFileError`."""
        ...

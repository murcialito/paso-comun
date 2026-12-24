"""Tipos de la señal interna de NDVI de Sentinel-2 por campaña (ADR 0165, historia #949).

La hija #953 crea lo que necesita la descarga y el lector de la caché; la hija #954 añade la
señal por tramo (estados, lectura por escena y evaluación de la serie); la #955 añadirá la
medición. Solo stdlib.
"""

import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from parcel_intel.domain.geometry import BBox
from parcel_intel.domain.provenance import Provenance

SENTINEL_NDVI_METHOD = "sentinel_ndvi@1"
SENTINEL_NDVI_SIGNAL_ACTIVE = False
"""Apagada: la enciende el fundador en una PR tras medir (#955), solo con `mejora: true`."""

PIXEL_SIZE_M = 10.0

# Umbrales iniciales NO validados (`umbral_validado: false`): cada cambio sube SENTINEL_NDVI_METHOD.
MIN_MEAN_WIDTH_M = 14.2
MIN_PURE_PIXELS = 8  # en la franja y en las colindantes
MIN_VALID_FRACTION = 0.5  # por escena y grupo
MIN_SCENES = 6
MIN_NEIGHBOUR_AMPLITUDE = 0.25  # p90 - p10 de las medianas de las colindantes
MAX_MEDIAN_ABS_DIFF = 0.10
MIN_CORRELATION = 0.7
CORRIDOR_M = 50.0  # semianchura del pasillo que recorta la franja al tramo
TOUCH_M = 1.0  # una parcela «toca» la franja a <= 1 m
EXCLUSION_M = 10.0  # alrededor de la franja de cualquier vía pecuaria
NEIGHBOUR_BAND_M = 100.0  # más allá de la exclusión

SignalStatus = Literal["firma_como_colindantes", "firma_distinta", "no_concluyente", "sin_datos"]
NoDataReason = Literal[
    "sin_capa_vias",
    "tramo_sin_via",
    "sin_cache_sentinel",
    "sin_tesela",
    "sin_catastro",
    "franja_estrecha",
    "pocos_pixeles_puros",
    "sin_parcelas_colindantes",
    "pocos_pixeles_colindantes",
    "pocas_escenas",
]  # el orden es la prioridad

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


@dataclass(frozen=True)
class StretchFootprint:
    strip_area_m2: float
    strip_pixels: frozenset[PixelKey]
    neighbour_pixels: frozenset[PixelKey]  # disjunto de strip_pixels por construcción
    neighbour_parcels: int


@dataclass(frozen=True)
class SceneReading:
    """Una escena válida para un tramo."""

    scene_id: str
    scene_date: date
    strip_median: float
    neighbour_median: float
    strip_valid: int
    neighbour_valid: int

    @property
    def difference(self) -> float:
        return self.strip_median - self.neighbour_median


@dataclass(frozen=True)
class StretchNdviReading:
    stretch_id: str
    indicio_ids: tuple[str, ...]
    route_id: str
    status: SignalStatus
    reason: NoDataReason | None
    mean_width_m: float | None
    strip_pixels: int
    neighbour_pixels: int
    neighbour_parcels: int
    series: tuple[SceneReading, ...]
    amplitude: float | None
    median_abs_difference: float | None
    correlation: float | None


@dataclass(frozen=True)
class MunicipalNdviReport:
    municipality_code: str
    campaign: Campaign
    method: str
    readings: tuple[StretchNdviReading, ...]  # por stretch_id
    scenes_searched: int
    scenes_failed: int
    provenance: tuple[Provenance, ...]


def pixels_in_bbox(pixels: frozenset[PixelKey], bbox: BBox) -> frozenset[PixelKey]:
    """Los píxeles cuyo cuadrado de 10 m cae entero dentro de `bbox` (bordes incluidos)."""
    min_x, min_y, max_x, max_y = bbox
    size = PIXEL_SIZE_M
    return frozenset(
        (i, j)
        for i, j in pixels
        if i * size >= min_x and (i + 1) * size <= max_x
        and j * size >= min_y and (j + 1) * size <= max_y
    )  # fmt: skip


def scene_reading(
    scene: NdviSceneRef, values: Mapping[PixelKey, float], footprint: StretchFootprint
) -> SceneReading | None:
    """Medianas de la franja y de las colindantes en una escena. `None` si algún grupo tiene
    menos del 50 % de sus píxeles puros válidos (o ninguno): la escena no cuenta para el tramo."""
    strip = [values[p] for p in footprint.strip_pixels if p in values]
    neighbour = [values[p] for p in footprint.neighbour_pixels if p in values]
    for valid, total in (
        (len(strip), len(footprint.strip_pixels)),
        (len(neighbour), len(footprint.neighbour_pixels)),
    ):
        if total == 0 or valid == 0 or valid / total < MIN_VALID_FRACTION:
            return None
    return SceneReading(
        scene_id=scene.scene_id,
        scene_date=scene.scene_date,
        strip_median=statistics.median(strip),
        neighbour_median=statistics.median(neighbour),
        strip_valid=len(strip),
        neighbour_valid=len(neighbour),
    )


def footprint_shortfall(
    stretch_length_m: float, footprint: StretchFootprint
) -> NoDataReason | None:
    """Primer motivo, por prioridad, por el que la huella no basta para leer el tramo."""
    width = mean_strip_width(stretch_length_m, footprint)
    if width < MIN_MEAN_WIDTH_M:
        return "franja_estrecha"
    if len(footprint.strip_pixels) < MIN_PURE_PIXELS:
        return "pocos_pixeles_puros"
    if footprint.neighbour_parcels == 0:
        return "sin_parcelas_colindantes"
    if len(footprint.neighbour_pixels) < MIN_PURE_PIXELS:
        return "pocos_pixeles_colindantes"
    return None


def mean_strip_width(stretch_length_m: float, footprint: StretchFootprint) -> float:
    """Anchura media de la franja del tramo: área / longitud del tramo (0 si no hay longitud)."""
    if stretch_length_m <= 0.0:
        return 0.0
    return footprint.strip_area_m2 / stretch_length_m


def signature_status(
    amplitude: float, median_abs_difference: float, correlation: float | None
) -> SignalStatus:
    """CA5 con la serie ya suficiente: amplitud baja `no_concluyente`; si la franja acompaña a
    las colindantes `firma_como_colindantes`, si no (o sin correlación) `firma_distinta`."""
    if amplitude < MIN_NEIGHBOUR_AMPLITUDE:
        return "no_concluyente"
    if (
        correlation is not None
        and median_abs_difference <= MAX_MEDIAN_ABS_DIFF
        and correlation >= MIN_CORRELATION
    ):
        return "firma_como_colindantes"
    return "firma_distinta"


def no_data_reading(
    stretch_id: str, indicio_ids: tuple[str, ...], route_id: str, reason: NoDataReason
) -> StretchNdviReading:
    return StretchNdviReading(
        stretch_id=stretch_id,
        indicio_ids=indicio_ids,
        route_id=route_id,
        status="sin_datos",
        reason=reason,
        mean_width_m=None,
        strip_pixels=0,
        neighbour_pixels=0,
        neighbour_parcels=0,
        series=(),
        amplitude=None,
        median_abs_difference=None,
        correlation=None,
    )


def assess_stretch(
    stretch_id: str,
    indicio_ids: tuple[str, ...],
    route_id: str,
    stretch_length_m: float,
    footprint: StretchFootprint,
    series: Sequence[SceneReading],
) -> StretchNdviReading:
    """Aplica en orden: anchura media, píxeles puros de la franja, parcelas colindantes, píxeles
    colindantes, escenas, amplitud y, por último, la firma (CA3, CA5). Los valores van sin
    redondear; se redondean al escribir."""
    readings = tuple(series)
    width = mean_strip_width(stretch_length_m, footprint)
    reason = footprint_shortfall(stretch_length_m, footprint)
    if reason is None and len(readings) < MIN_SCENES:
        reason = "pocas_escenas"
    if reason is not None:
        return StretchNdviReading(
            stretch_id=stretch_id,
            indicio_ids=indicio_ids,
            route_id=route_id,
            status="sin_datos",
            reason=reason,
            mean_width_m=width,
            strip_pixels=len(footprint.strip_pixels),
            neighbour_pixels=len(footprint.neighbour_pixels),
            neighbour_parcels=footprint.neighbour_parcels,
            series=readings if reason == "pocas_escenas" else (),
            amplitude=None,
            median_abs_difference=None,
            correlation=None,
        )
    neighbour = [r.neighbour_median for r in readings]
    deciles = statistics.quantiles(neighbour, n=10, method="inclusive")
    amplitude = deciles[8] - deciles[0]
    median_abs = statistics.median(abs(r.difference) for r in readings)
    correlation: float | None
    try:
        correlation = statistics.correlation([r.strip_median for r in readings], neighbour)
    except statistics.StatisticsError:
        correlation = None  # varianza nula: la franja (o las colindantes) no varían
    return StretchNdviReading(
        stretch_id=stretch_id,
        indicio_ids=indicio_ids,
        route_id=route_id,
        status=signature_status(amplitude, median_abs, correlation),
        reason=None,
        mean_width_m=width,
        strip_pixels=len(footprint.strip_pixels),
        neighbour_pixels=len(footprint.neighbour_pixels),
        neighbour_parcels=footprint.neighbour_parcels,
        series=readings,
        amplitude=amplitude,
        median_abs_difference=median_abs,
        correlation=correlation,
    )

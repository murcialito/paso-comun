"""Señal «parcela en la franja» de la vía pecuaria (historia #443, ADR 0087).

Por pieza de vía pecuaria (#36), qué fracción de su franja cae en parcelas de Catastro de
camino (rústica de número >= 9000), en parcelas que no son camino (rústica < 9000), en otras
parcelas (referencia no rústica) y fuera de toda parcela, y qué parte de la región «no camino»
queda tras erosionarla una banda de tolerancia (el **núcleo**). El veredicto se toma sobre la
fracción de núcleo: es un **indicio a verificar**, nunca un dictamen. Los linderos de Catastro
no son fehacientes. El dominio solo recibe áreas y un recuento (las calcula un port, ADR 0032):
ni referencias catastrales ni geometrías de parcela. Solo stdlib.
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.provenance import Provenance

PARCEL_STRIP_METHOD = "parcela_en_franja@1"
PARCEL_STRIP_SIGNAL = "parcela_en_franja"
STRIP_SOURCE_IDEM = "idem_superficie"
"""De dónde sale la franja: la superficie de la vía en la IDEM (cartografía, no deslinde)."""

# Umbrales de producto: valores iniciales NO validados, a calibrar en #444 (ADR 0087).
# Cambiar cualquiera sube la versión del método.
PARCEL_STRIP_TOLERANCE_M = 3.0
"""Banda de tolerancia: erosión de la región no camino (error de lindero de Catastro)."""
PARCEL_STRIP_THRESHOLD = 0.15
"""Indicio si la fracción de núcleo es igual o superior."""
MEDIUM_CONFIDENCE_FRACTION = 0.30
"""Confianza `media` desde esta fracción de núcleo; por debajo, `baja`."""
HIGH_CONFIDENCE_FRACTION = 0.50
"""Confianza `alta` desde esta fracción de núcleo."""
MIN_PIECE_AREA_M2 = 500.0
"""Por debajo, la pieza es una astilla del recorte con el término: `no_evaluable`."""

_SUM_TOLERANCE = 1e-9
_AREA_TOLERANCE_M2 = 1e-6

PARCEL_STRIP_TEXT = (
    "Una parte de la franja de la vía pecuaria (cartografía de la IDEM, no deslinde) cae dentro "
    "de parcelas de Catastro que no figuran como camino, más allá de una banda de tolerancia. "
    "Los linderos de Catastro no son fehacientes y pueden desviarse varios metros: indicio a "
    "verificar sobre el terreno, no es un dictamen."
)
NOTICE = (
    "Indicio automático a verificar; no es un dictamen. Los linderos de Catastro no son "
    "fehacientes. Fichero interno: deriva de Catastro (licencia INSPIRE) y no se publica."
)

ParcelStripOutcome = Literal["indicio", "sin_indicio", "no_evaluable", "sin_datos"]
ParcelStripConfidence = Literal["alta", "media", "baja"]
MunicipalParcelStripOutcome = Literal["evaluado", "sin_vias"]


def _finite_non_negative(value: float) -> bool:
    return math.isfinite(value) and value >= 0.0


def _within(value: float, limit: float) -> bool:
    return value <= limit * (1 + _SUM_TOLERANCE) + _AREA_TOLERANCE_M2


@dataclass(frozen=True)
class ParcelStripCover:
    """Lo que devuelve el port: solo áreas (m²) y un recuento, nunca geometrías ni
    referencias. Lo solapado ya viene asignado por prioridad camino > no camino > otra."""

    strip_area_m2: float
    road_m2: float
    """En parcela de camino (rústica >= 9000)."""
    non_road_m2: float
    """En parcela rústica < 9000, sin lo ya asignado a camino."""
    other_m2: float
    """En parcela de referencia no rústica, sin lo anterior."""
    core_m2: float
    """Franja ∩ erosión(unión(no camino) − unión(camino), tolerancia)."""
    largest_core_patch_m2: float
    """Mayor parte conexa del núcleo dentro de la franja."""
    non_road_parcel_count: int
    """Parcelas no camino que tocan el núcleo con área > 1e-6 m²."""

    def __post_init__(self) -> None:
        areas = (
            self.strip_area_m2,
            self.road_m2,
            self.non_road_m2,
            self.other_m2,
            self.core_m2,
            self.largest_core_patch_m2,
        )
        if not all(_finite_non_negative(a) for a in areas):
            raise ValueError("contrato del port roto: las áreas deben ser finitas y no negativas")
        if self.non_road_parcel_count < 0:
            raise ValueError("contrato del port roto: recuento de parcelas negativo")
        if not _within(self.road_m2 + self.non_road_m2 + self.other_m2, self.strip_area_m2):
            raise ValueError("contrato del port roto: el área en parcela supera la de la franja")
        if not _within(self.core_m2, self.non_road_m2):
            raise ValueError("contrato del port roto: el núcleo supera el área no camino")
        if not _within(self.largest_core_patch_m2, self.core_m2):
            raise ValueError("contrato del port roto: la mayor mancha supera el núcleo")
        if self.core_m2 > _AREA_TOLERANCE_M2 and self.non_road_parcel_count < 1:
            raise ValueError("contrato del port roto: núcleo sin ninguna parcela no camino")


@dataclass(frozen=True)
class ParcelStripAssessment:
    outcome: ParcelStripOutcome
    piece_area_m2: float | None = None
    road_fraction: float | None = None
    non_road_fraction: float | None = None
    other_fraction: float | None = None
    unparcelled_fraction: float | None = None
    core_fraction: float | None = None
    largest_core_patch_m2: float | None = None
    non_road_parcel_count: int | None = None
    confidence: ParcelStripConfidence | None = None  # solo con indicio
    reason: str | None = None  # solo con no_evaluable y sin_datos


def too_small(piece_area_m2: float) -> ParcelStripAssessment:
    """Una astilla del recorte: `no_evaluable` con motivo (y no se pide ninguna tesela)."""
    return ParcelStripAssessment(
        outcome="no_evaluable",
        piece_area_m2=piece_area_m2,
        reason=(
            f"pieza de {piece_area_m2:.0f} m², por debajo del área mínima evaluable "
            f"({MIN_PIECE_AREA_M2:.0f} m²)"
        ),
    )


def no_data(reason: str) -> ParcelStripAssessment:
    """Sin datos de Catastro: nunca «sin indicio»."""
    return ParcelStripAssessment(outcome="sin_datos", reason=reason)


def confidence_band(core_fraction: float) -> ParcelStripConfidence:
    if core_fraction >= HIGH_CONFIDENCE_FRACTION:
        return "alta"
    if core_fraction >= MEDIUM_CONFIDENCE_FRACTION:
        return "media"
    return "baja"


def _clamp(value: float) -> float:
    return min(1.0, max(0.0, value))


def assess_parcel_strip(cover: ParcelStripCover) -> ParcelStripAssessment:
    """Veredicto de una pieza. Las cuatro fracciones suman 1 sobre el área de la pieza (nunca
    se renormaliza salvo el exceso de redondeo); indicio si el núcleo alcanza el umbral."""
    area = cover.strip_area_m2
    if area < MIN_PIECE_AREA_M2:
        return too_small(area)
    road = _clamp(cover.road_m2 / area)
    non_road = _clamp(cover.non_road_m2 / area)
    other = _clamp(cover.other_m2 / area)
    covered = road + non_road + other
    if covered > 1.0:  # solo por redondeo, dentro de la tolerancia de `ParcelStripCover`
        road, non_road, other = road / covered, non_road / covered, other / covered
    unparcelled = max(0.0, 1.0 - road - non_road - other)
    core = min(_clamp(cover.core_m2 / area), non_road)
    indicio = core >= PARCEL_STRIP_THRESHOLD
    return ParcelStripAssessment(
        outcome="indicio" if indicio else "sin_indicio",
        piece_area_m2=area,
        road_fraction=road,
        non_road_fraction=non_road,
        other_fraction=other,
        unparcelled_fraction=unparcelled,
        core_fraction=core,
        largest_core_patch_m2=cover.largest_core_patch_m2,
        non_road_parcel_count=cover.non_road_parcel_count,
        confidence=confidence_band(core) if indicio else None,
    )


def decile_histogram(values: Iterable[float | None]) -> tuple[int, ...]:
    """Diez enteros: valores por décima; los `None` no cuentan y el último cubo incluye 1."""
    bins = [0] * 10
    for value in values:
        if value is None:
            continue
        bins[min(9, max(0, math.floor(value * 10)))] += 1
    return tuple(bins)


@dataclass(frozen=True)
class PieceParcelStripResult:
    """Resultado de una pieza. `piece_id` es el de `width_signal.piece_ids` (`CD_VP` o
    `CD_VP-k`); `trail_code` y `name` son datos públicos de la IDEM."""

    piece_id: str
    trail_code: str
    name: str
    geometry: Geometry  # la pieza de la IDEM, EPSG:25830
    assessment: ParcelStripAssessment


@dataclass(frozen=True)
class MunicipalParcelStripReport:
    """Resultado de un municipio. Solo `evaluado` se escribe (también con piezas `sin_datos`)."""

    municipality_code: str
    outcome: MunicipalParcelStripOutcome
    method: str
    strip_source: str
    trail_provenance: tuple[Provenance, ...]
    cadastral_provenance: tuple[Provenance, ...]
    pieces: tuple[PieceParcelStripResult, ...]
    notice: str = NOTICE

    def count(self, outcome: ParcelStripOutcome) -> int:
        return sum(1 for p in self.pieces if p.assessment.outcome == outcome)

    def count_confidence(self, confidence: ParcelStripConfidence) -> int:
        return sum(1 for p in self.pieces if p.assessment.confidence == confidence)

    @property
    def core_histogram(self) -> tuple[int, ...]:
        return decile_histogram(p.assessment.core_fraction for p in self.pieces)

    @property
    def non_road_histogram(self) -> tuple[int, ...]:
        return decile_histogram(p.assessment.non_road_fraction for p in self.pieces)

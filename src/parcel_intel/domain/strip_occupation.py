"""Señal «franja de la vía pecuaria cubierta por recintos SIGPAC agrícolas» (historia #241,
ADR 0071).

Por pieza de vía pecuaria (#36), la fracción de su franja que cae bajo recintos SIGPAC de uso
agrícola. El denominador es el área de la pieza, incluida la parte sin recinto: nunca se
renormaliza. El uso SIGPAC es orientativo (declaración de ayudas PAC): el resultado es un
**indicio a verificar**, nunca un dictamen. Sin identificadores de recinto ni titularidad:
el dominio solo recibe áreas por uso (las calcula un port, ADR 0032). Solo stdlib.
"""

import math
from dataclasses import dataclass
from typing import Literal

from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.provenance import Provenance

OCCUPATION_METHOD = "ocupacion_franja_sigpac@1"
OCCUPATION_SIGNAL = "ocupacion_franja_sigpac"

AGRICULTURAL_USE_CODES: frozenset[str] = frozenset(
    {"TA", "OV", "VI", "FY", "FS", "TH", "VO", "VF", "OF", "FV", "FL", "IV"}
)
"""Tierras arables, olivar, viñedo, frutales, frutos secos, huerta, mixtos e invernaderos
(tabla de #216)."""

NON_AGRICULTURAL_USE_CODES: frozenset[str] = frozenset(
    {"PR", "PS", "PA", "FO", "CA", "IM", "ED", "ZU", "AG"}
)
"""Pastos, forestal, viales (`CA`) y otros no agrícolas: nunca indicio. Un uso vacío o fuera
de las dos tablas (`FF`) queda sin clasificar y nunca cuenta como agrícola (CA11)."""

# Umbrales de producto: valores iniciales NO validados, a revisar con el fundador (ADR 0071).
# Cambiar cualquiera sube la versión del método.
OCCUPATION_THRESHOLD = 0.50
"""Indicio si la fracción agrícola es igual o superior."""
HIGH_CONFIDENCE_FRACTION = 0.80
"""Confianza `alta` desde esta fracción."""
MEDIUM_CONFIDENCE_FRACTION = 0.65
"""Confianza `media` desde esta fracción; por debajo, `baja`."""
MIN_PIECE_AREA_M2 = 500.0
"""Por debajo, la pieza es una astilla del recorte con el término: `no_evaluable`."""

_SUM_TOLERANCE = 1e-9
_AREA_TOLERANCE_M2 = 1e-6

OCCUPATION_TEXT = (
    "Una parte de la franja de la vía pecuaria coincide con recintos de uso agrícola en "
    "SIGPAC. El uso de SIGPAC es orientativo (declaración de ayudas PAC) y puede no coincidir "
    "con el uso real: indicio a verificar sobre el terreno, no es un dictamen."
)
NOTICE = (
    "Indicio automático a verificar; no es un dictamen. Uso SIGPAC orientativo. "
    "Fichero interno: deriva de SIGPAC (licencia asumida) y no se publica."
)

OccupationOutcome = Literal["indicio", "sin_indicio", "no_evaluable"]
OccupationConfidence = Literal["alta", "media", "baja"]
UseClass = Literal["agricola", "no_agricola", "sin_clasificar"]
MunicipalOccupationOutcome = Literal["evaluado", "sin_vias", "sin_datos"]


def use_class(use_code: str) -> UseClass:
    if use_code in AGRICULTURAL_USE_CODES:
        return "agricola"
    if use_code in NON_AGRICULTURAL_USE_CODES:
        return "no_agricola"
    return "sin_clasificar"


@dataclass(frozen=True)
class UseArea:
    """Área de la franja asignada a un uso SIGPAC (tal cual, puede ser "")."""

    use_code: str
    area_m2: float


@dataclass(frozen=True)
class StripCover:
    """Lo que devuelve el port: área de la franja y área cubierta por cada uso, sin contar
    dos veces lo solapado. `by_use` va ordenado por código y sin repetir."""

    strip_area_m2: float
    by_use: tuple[UseArea, ...]

    def __post_init__(self) -> None:
        if not (math.isfinite(self.strip_area_m2) and self.strip_area_m2 >= 0.0):
            raise ValueError("el área de la franja debe ser finita y no negativa")
        codes = [u.use_code for u in self.by_use]
        if codes != sorted(set(codes)):
            raise ValueError("los usos deben ir ordenados por código y sin repetir")
        for use in self.by_use:
            if not (math.isfinite(use.area_m2) and use.area_m2 >= 0.0):
                raise ValueError("las áreas por uso deben ser finitas y no negativas")
        total = sum(u.area_m2 for u in self.by_use)
        if total > self.strip_area_m2 * (1 + _SUM_TOLERANCE) + _AREA_TOLERANCE_M2:
            raise ValueError("el área cubierta supera la de la franja: contrato del port roto")


@dataclass(frozen=True)
class UseShare:
    use_code: str
    fraction: float


@dataclass(frozen=True)
class OccupationAssessment:
    outcome: OccupationOutcome
    agricultural_fraction: float | None = None
    non_agricultural_fraction: float | None = None
    unclassified_fraction: float | None = None
    uncovered_fraction: float | None = None
    agricultural_uses: tuple[UseShare, ...] = ()  # fracción desc, código asc
    confidence: OccupationConfidence | None = None  # solo con indicio
    reason: str | None = None  # solo con no_evaluable


def confidence_band(fraction: float) -> OccupationConfidence:
    if fraction >= HIGH_CONFIDENCE_FRACTION:
        return "alta"
    if fraction >= MEDIUM_CONFIDENCE_FRACTION:
        return "media"
    return "baja"


def _clamp(value: float) -> float:
    return min(1.0, max(0.0, value))


def assess_occupation(cover: StripCover) -> OccupationAssessment:
    """Veredicto de una pieza. Una astilla (área menor que `MIN_PIECE_AREA_M2`, incluido 0)
    es `no_evaluable` aunque la cubra entera un recinto agrícola (CA10)."""
    area = cover.strip_area_m2
    if area < MIN_PIECE_AREA_M2:
        return OccupationAssessment(
            outcome="no_evaluable",
            reason=(
                f"pieza de {area:.0f} m², por debajo del área mínima evaluable "
                f"({MIN_PIECE_AREA_M2:.0f} m²)"
            ),
        )
    sums: dict[UseClass, float] = {"agricola": 0.0, "no_agricola": 0.0, "sin_clasificar": 0.0}
    shares: list[UseShare] = []
    for use in cover.by_use:
        kind = use_class(use.use_code)
        sums[kind] += use.area_m2
        if kind == "agricola" and use.area_m2 > 0.0:
            shares.append(UseShare(use.use_code, _clamp(use.area_m2 / area)))
    agricultural = _clamp(sums["agricola"] / area)
    non_agricultural = _clamp(sums["no_agricola"] / area)
    unclassified = _clamp(sums["sin_clasificar"] / area)
    covered = agricultural + non_agricultural + unclassified
    if covered > 1.0:  # solo por redondeo, dentro de la tolerancia de `StripCover` (CA11)
        agricultural, non_agricultural, unclassified = (
            agricultural / covered,
            non_agricultural / covered,
            unclassified / covered,
        )
    uncovered = max(0.0, 1.0 - agricultural - non_agricultural - unclassified)
    shares.sort(key=lambda s: (-s.fraction, s.use_code))
    indicio = agricultural >= OCCUPATION_THRESHOLD
    return OccupationAssessment(
        outcome="indicio" if indicio else "sin_indicio",
        agricultural_fraction=agricultural,
        non_agricultural_fraction=non_agricultural,
        unclassified_fraction=unclassified,
        uncovered_fraction=uncovered,
        agricultural_uses=tuple(shares),
        confidence=confidence_band(agricultural) if indicio else None,
    )


def fraction_histogram(assessments: tuple[OccupationAssessment, ...]) -> tuple[int, ...]:
    """Diez enteros: piezas evaluables por décima de fracción agrícola; la última incluye 1."""
    bins = [0] * 10
    for assessment in assessments:
        fraction = assessment.agricultural_fraction
        if fraction is None:
            continue
        bins[min(9, math.floor(fraction * 10))] += 1
    return tuple(bins)


@dataclass(frozen=True)
class PieceOccupationResult:
    """Resultado de una pieza. `piece_id` es el de `width_signal.piece_ids` (`CD_VP` o
    `CD_VP-k`); `trail_code` y `name` son datos públicos de IDEM."""

    piece_id: str
    trail_code: str
    name: str
    geometry: Geometry  # la pieza, EPSG:25830
    assessment: OccupationAssessment


@dataclass(frozen=True)
class SigpacVersion:
    """Evidencia de la capa SIGPAC usada (CA1), sin identificadores de recinto."""

    provenance: Provenance  # redistribution INTERNAL_ONLY
    data_date: str  # <updated> del feed del municipio
    source_sha256: str  # sha256 del ZIP cacheado


@dataclass(frozen=True)
class MunicipalOccupationReport:
    """Resultado de un municipio. Solo `evaluado` se escribe (también sin indicios)."""

    municipality_code: str
    outcome: MunicipalOccupationOutcome
    method: str
    trail_provenance: tuple[Provenance, ...]
    sigpac: SigpacVersion | None
    pieces: tuple[PieceOccupationResult, ...]
    reason: str | None = None  # motivo de `sin_datos`
    notice: str = NOTICE

    def count(self, outcome: OccupationOutcome) -> int:
        return sum(1 for p in self.pieces if p.assessment.outcome == outcome)

    def count_confidence(self, confidence: OccupationConfidence) -> int:
        return sum(1 for p in self.pieces if p.assessment.confidence == confidence)

    @property
    def histogram(self) -> tuple[int, ...]:
        return fraction_histogram(tuple(p.assessment for p in self.pieces))

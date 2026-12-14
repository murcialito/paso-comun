"""Precisión con casos de campo — historia #548, ADR 0142 (desarrolla el ADR 0125 §8 y §9).

Los casos de campo (`casos_campo@1`) salen de tramos que señaló el propio sistema: miden la
**precisión**, nunca la cobertura. Cada caso se clasifica, en este orden:

1. `caso_caducado`: su elemento ya no existe o su huella cambió en la **referencia** de la que
   salió (`stale_field_cases`).
2. `ya_no_senalado`: ningún elemento del **método medido** de su municipio lo cubre con
   `MATCH_CRITERION_V1` (fracción de la longitud del caso, ponderada por línea).
3. Si no, es evaluable: verdadero positivo (`positivo`) o falso positivo (`negativo`).

La cifra solo se da con `FIELD_CASE_MIN_EVALUABLE` evaluables o más; por debajo, solo
recuentos. Las colecciones (`indicios`, `candidatos`) nunca se mezclan. Solo enteros y
valores cerrados: ni ids ni geometrías salen de aquí. Solo stdlib y `domain`.
"""

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Literal, get_args

from parcel_intel.domain import field_case
from parcel_intel.domain.candidate_evaluation import (
    METRIC_SRID,
    SAMPLE_STEP_M,
    CandidateEvaluationInputError,
    EvaluableCandidate,
    MatchCriterion,
    line_overlap_fraction,
)
from parcel_intel.domain.field_case import (
    EXCLUSION_REASONS,
    ExclusionReason,
    FieldCase,
    FieldCaseFile,
    stale_field_cases,
)
from parcel_intel.domain.field_check import FieldCollection
from parcel_intel.domain.geometry import (
    BBox,
    LineGeometry,
    MultiLineGeometry,
    bbox_of,
    expand_bbox,
    shape_segments,
)

FieldPrecisionOutReason = Literal["caso_caducado", "ya_no_senalado"]
FIELD_PRECISION_OUT_REASONS: Final[tuple[FieldPrecisionOutReason, ...]] = get_args(
    FieldPrecisionOutReason
)
NOT_ENOUGH_FIELD_CASES: Final = "no hay casos suficientes para cifrar"
NO_FIELD_CASES: Final = "no hay casos de campo"
FIELD_PRECISION_COLLECTIONS: Final[tuple[FieldCollection, ...]] = ("indicios", "candidatos")


class InvalidFieldPrecisionError(ValueError):
    """Unos recuentos de precisión de campo no cuadran. Mensaje sin valores."""


def _is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


@dataclass(frozen=True)
class FieldPrecision:
    """Recuentos de una colección en un municipio (o en el total). Solo enteros."""

    cases: int
    positives: int
    negatives: int
    stale: int  # caso_caducado
    no_longer_flagged: int  # ya_no_senalado
    true_positives: int
    false_positives: int
    excluded: tuple[tuple[ExclusionReason, int], ...]  # los 9 de EXCLUSION_REASONS, con 0

    def __post_init__(self) -> None:
        counts = [
            self.cases,
            self.positives,
            self.negatives,
            self.stale,
            self.no_longer_flagged,
            self.true_positives,
            self.false_positives,
        ]
        counts += [n for _, n in self.excluded]
        if not all(_is_count(n) for n in counts):
            raise InvalidFieldPrecisionError("precisión de campo: recuento no válido")
        if tuple(reason for reason, _ in self.excluded) != EXCLUSION_REASONS:
            raise InvalidFieldPrecisionError("precisión de campo: faltan motivos o no van en orden")
        if self.cases != self.positives + self.negatives:
            raise InvalidFieldPrecisionError("precisión de campo: casos != positivos + negativos")
        if self.cases != (
            self.stale + self.no_longer_flagged + self.true_positives + self.false_positives
        ):
            raise InvalidFieldPrecisionError("precisión de campo: la clasificación no cuadra")
        if self.true_positives > self.positives or self.false_positives > self.negatives:
            raise InvalidFieldPrecisionError("precisión de campo: más aciertos que etiquetas")

    @property
    def evaluable(self) -> int:
        return self.true_positives + self.false_positives

    @property
    def sufficient(self) -> bool:
        # Se lee del módulo en cada llamada: el mínimo vive en un único sitio (ADR 0125 §9).
        return self.evaluable >= field_case.FIELD_CASE_MIN_EVALUABLE

    @property
    def precision(self) -> float | None:
        if not self.sufficient or self.evaluable == 0:
            return None
        return self.true_positives / self.evaluable

    def excluded_count(self, reason: ExclusionReason) -> int:
        return dict(self.excluded)[reason]


EMPTY_FIELD_PRECISION: Final = FieldPrecision(
    0, 0, 0, 0, 0, 0, 0, tuple((reason, 0) for reason in EXCLUSION_REASONS)
)


def merge_field_precision(items: Iterable[FieldPrecision]) -> FieldPrecision:
    """Suma de recuentos (el total del piloto de una colección)."""
    listed = list(items)
    return FieldPrecision(
        cases=sum(item.cases for item in listed),
        positives=sum(item.positives for item in listed),
        negatives=sum(item.negatives for item in listed),
        stale=sum(item.stale for item in listed),
        no_longer_flagged=sum(item.no_longer_flagged for item in listed),
        true_positives=sum(item.true_positives for item in listed),
        false_positives=sum(item.false_positives for item in listed),
        excluded=tuple(
            (reason, sum(item.excluded_count(reason) for item in listed))
            for reason in EXCLUSION_REASONS
        ),
    )


@dataclass(frozen=True)
class MunicipalFieldPrecision:
    municipality_code: str
    by_collection: tuple[tuple[FieldCollection, FieldPrecision], ...]  # indicios, candidatos

    def __post_init__(self) -> None:
        collections = tuple(collection for collection, _ in self.by_collection)
        if collections != FIELD_PRECISION_COLLECTIONS:
            raise InvalidFieldPrecisionError("precisión de campo: colecciones incompletas")

    def collection(self, collection: FieldCollection) -> FieldPrecision:
        return dict(self.by_collection)[collection]


def _line_length(line: Sequence[tuple[float, float]]) -> float:
    return math.fsum(
        math.hypot(bx - ax, by - ay) for (ax, ay), (bx, by) in zip(line, line[1:], strict=False)
    )


def case_overlap_fraction(
    case: MultiLineGeometry, shape: MultiLineGeometry, max_distance_m: float, step_m: float
) -> float:
    """Fracción de la longitud total de `case` a `<= max_distance_m` de `shape`: la de cada
    línea (`line_overlap_fraction`) ponderada por su longitud (CA13). 0.0 sin longitud."""
    covered: list[float] = []
    lengths: list[float] = []
    for line in case.lines:
        length = _line_length(line)
        if length == 0:
            continue
        fraction = line_overlap_fraction(
            LineGeometry(line, case.srid), shape, max_distance_m, step_m
        )
        lengths.append(length)
        covered.append(fraction * length)
    total = math.fsum(lengths)
    if total == 0:
        return 0.0
    return math.fsum(covered) / total


def _bboxes_intersect(a: BBox, b: BBox) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def _check_srid(measured: Sequence[EvaluableCandidate]) -> None:
    for item in measured:
        if item.shape.srid != METRIC_SRID:
            raise CandidateEvaluationInputError(f"un elemento medido no está en EPSG:{METRIC_SRID}")


def is_flagged(
    case: FieldCase,
    measured: Sequence[EvaluableCandidate],
    criterion: MatchCriterion,
    municipality_code: str,
    step_m: float = SAMPLE_STEP_M,
) -> bool:
    """`True` si algún elemento del método medido del municipio cubre `>= min_overlap` de la
    longitud del caso a `<= max_distance_m` (por elemento, no por unión, como el arnés)."""
    _check_srid(measured)
    case_bbox = bbox_of(case.geometry)
    for item in measured:
        if item.municipality_ine != municipality_code or not shape_segments(item.shape):
            continue
        reach = expand_bbox(bbox_of(item.shape), criterion.max_distance_m)
        if not _bboxes_intersect(reach, case_bbox):
            continue
        overlap = case_overlap_fraction(case.geometry, item.shape, criterion.max_distance_m, step_m)
        if overlap >= criterion.min_overlap:
            return True
    return False


def measure_field_precision(
    file: FieldCaseFile,
    current: Mapping[tuple[str, str], str],
    measured: Sequence[EvaluableCandidate],
    criterion: MatchCriterion,
    step_m: float = SAMPLE_STEP_M,
) -> MunicipalFieldPrecision:
    """Recuentos de un municipio. `current` es (colección, id) -> huella en la **referencia**;
    `measured`, el método medido en EPSG:25830 (los de otro municipio se ignoran)."""
    _check_srid(measured)
    code = file.municipality_code
    local = [item for item in measured if item.municipality_ine == code]
    stale = {case.key for case in stale_field_cases(file, current)}
    by_collection: list[tuple[FieldCollection, FieldPrecision]] = []
    for collection in FIELD_PRECISION_COLLECTIONS:
        cases = [case for case in file.cases if case.collection == collection]
        n_stale = n_gone = tp = fp = 0
        for case in cases:
            if case.key in stale:
                n_stale += 1
            elif not is_flagged(case, local, criterion, code, step_m):
                n_gone += 1
            elif case.label == "positivo":
                tp += 1
            else:
                fp += 1
        positives = sum(1 for case in cases if case.label == "positivo")
        by_collection.append(
            (
                collection,
                FieldPrecision(
                    cases=len(cases),
                    positives=positives,
                    negatives=len(cases) - positives,
                    stale=n_stale,
                    no_longer_flagged=n_gone,
                    true_positives=tp,
                    false_positives=fp,
                    excluded=file.collection_summary(collection).excluded,
                ),
            )
        )
    return MunicipalFieldPrecision(code, tuple(by_collection))

"""Informe por (destinatario, municipio): tramos aprobados, resumen e índice (historia #570).

Un `Report` agrupa los tramos a verificar aprobados y vigentes de un municipio que van a un
mismo destinatario (la competencia sale de #568, `domain/report_recipient.py`). Lleva un
resumen (número de tramos, recuento por tipo de indicio, evidencia, prioridad de red) y, por
tramo, el estado de comprobación de campo con valor cerrado. Un `ReportIndex` reúne los
informes de un mismo destinatario cuando se piden varios municipios; el modelo de datos sigue
siendo uno por (destinatario, municipio).

Lenguaje de indicio: son tramos a verificar, no dictámenes. La prioridad de red es un orden
de revisión, nunca gravedad (ADR 0065). Nada de titularidad, referencias catastrales, ids de
trazado, correos ni teléfonos: el informe solo lleva ids de candidato (públicos), ids de
destinatario y valores cerrados. Puro, determinista y sin reloj. Solo stdlib y `domain`.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal, get_args

from parcel_intel.domain.candidate_review import ReviewMode, is_candidate_id
from parcel_intel.domain.convergence import ConvergenceValue, YearSpan
from parcel_intel.domain.cut_candidate import CONDITION_ORDER, CutCondition
from parcel_intel.domain.legal_status import TRAIL_LEGAL_STATES, TrailLegalState
from parcel_intel.domain.network_priority import CLOSING_SENTENCE, review_queue_key
from parcel_intel.domain.report_recipient import (
    COMPETENCE_AREAS,
    CompetenceArea,
    is_municipality_code,
    text_problem,
)
from parcel_intel.domain.trail import SourceKind

FieldCheck = Literal["comprobado", "sin_comprobar"]
FIELD_CHECKS: tuple[FieldCheck, ...] = get_args(FieldCheck)
DEFAULT_FIELD_CHECK: FieldCheck = "sin_comprobar"
"""Comprobación de campo (CA3): valor cerrado y `sin_comprobar` por defecto. No es
obligatoria; si #503 la define, se conecta después."""

HISTORIC_SOURCES: tuple[SourceKind, ...] = (
    "planimetria_historica",
    "mtn50_historico",
    "minuta_mtn50_historica",
    "plano_real_sitio_historico",
    "topografia_grabada_historica",
)
"""Fuentes de «mapas antiguos» (las filas históricas de la tabla de convergencia)."""

HISTORIC_VALUES: tuple[ConvergenceValue, ...] = ("aparece", "no_aparece", "sin_cobertura")
_REVIEW_MODES: tuple[str, ...] = ("simple", "doble", "desempate")


class InvalidMunicipalReportError(ValueError):
    """Un informe, su resumen o su índice no cumplen el modelo. El mensaje nombra el campo."""


@dataclass(frozen=True)
class HistoricMapEvidence:
    """Lo que dice una fuente histórica sobre el tramo."""

    source: SourceKind
    value: ConvergenceValue  # aparece | no_aparece | sin_cobertura
    years: YearSpan | None

    def __post_init__(self) -> None:
        if self.source not in HISTORIC_SOURCES:
            raise InvalidMunicipalReportError("mapa antiguo: la fuente no es histórica")
        if self.value not in HISTORIC_VALUES:
            raise InvalidMunicipalReportError("mapa antiguo: valor no reconocido")


@dataclass(frozen=True)
class StretchEvidence:
    """Evidencia de un tramo: estado jurídico de la vía pecuaria (deslinde y clasificación,
    `sin_datos` si el tramo no es de vía pecuaria o no consta) y mapas antiguos. «Sin datos»
    no afirma ausencia: no localizado."""

    legal_state: TrailLegalState
    historic_maps: tuple[HistoricMapEvidence, ...]  # orden de `HISTORIC_SOURCES`

    def __post_init__(self) -> None:
        if self.legal_state not in TRAIL_LEGAL_STATES:
            raise InvalidMunicipalReportError("evidencia: estado jurídico no reconocido")
        sources = [m.source for m in self.historic_maps]
        if len(set(sources)) != len(sources):
            raise InvalidMunicipalReportError("evidencia: mapas antiguos repetidos")
        if sources != sorted(sources, key=HISTORIC_SOURCES.index):
            raise InvalidMunicipalReportError("evidencia: mapas antiguos fuera de orden")

    @property
    def appears_in_historic_map(self) -> bool:
        return any(m.value == "aparece" for m in self.historic_maps)


@dataclass(frozen=True)
class ReportStretch:
    """Un tramo aprobado vigente del informe. `priority_score` es el orden de revisión de
    la red (None si no hay prioridad calculada, con su motivo): nunca gravedad."""

    candidate_id: str
    conditions: tuple[CutCondition, ...]  # tipos de indicio, en `CONDITION_ORDER`
    confidence: float
    competence_area: CompetenceArea
    review_mode: ReviewMode
    priority_score: int | None
    priority_reason: str | None
    evidence: StretchEvidence
    field_check: FieldCheck = DEFAULT_FIELD_CHECK

    def __post_init__(self) -> None:
        if not is_candidate_id(self.candidate_id):
            raise InvalidMunicipalReportError("tramo: candidate_id no son 16 hexadecimales")
        if not self.conditions or any(c not in CONDITION_ORDER for c in self.conditions):
            raise InvalidMunicipalReportError("tramo: tipos de indicio no válidos")
        if list(self.conditions) != [c for c in CONDITION_ORDER if c in self.conditions]:
            raise InvalidMunicipalReportError("tramo: tipos de indicio fuera de orden")
        if not 0.0 <= self.confidence <= 1.0:
            raise InvalidMunicipalReportError("tramo: confianza fuera de [0, 1]")
        if self.competence_area not in COMPETENCE_AREAS:
            raise InvalidMunicipalReportError("tramo: área de competencia no reconocida")
        if self.review_mode not in _REVIEW_MODES:
            raise InvalidMunicipalReportError("tramo: modalidad de revisión no reconocida")
        if self.field_check not in FIELD_CHECKS:
            raise InvalidMunicipalReportError("tramo: estado de comprobación no reconocido")
        if (self.priority_score is None) == (self.priority_reason is None):
            raise InvalidMunicipalReportError(
                "tramo: la prioridad lleva puntuación o motivo, uno solo"
            )
        if self.priority_score is not None and self.priority_score < 0:
            raise InvalidMunicipalReportError("tramo: la puntuación no puede ser negativa")
        if self.priority_reason is not None:
            problem = text_problem(self.priority_reason)
            if problem is not None:
                raise InvalidMunicipalReportError(f"tramo: motivo de prioridad {problem}")

    def order_key(self) -> tuple[int, int, float, str]:
        """Orden de la cola de revisión (#215): prioridad calculada primero, por puntuación
        desc; luego confianza desc y `candidate_id` asc."""
        return review_queue_key(self.priority_score, self.confidence, self.candidate_id)


@dataclass(frozen=True)
class ReportSummary:
    """Resumen de un informe. Los recuentos por tipo cuentan cada tipo de indicio de cada
    tramo (un tramo con dos tipos cuenta en ambos); los demás suman el número de tramos."""

    stretch_count: int
    type_counts: tuple[tuple[CutCondition, int], ...]  # siempre los de CONDITION_ORDER
    legal_state_counts: tuple[tuple[TrailLegalState, int], ...]  # siempre TRAIL_LEGAL_STATES
    with_historic_map: int  # tramos que aparecen en algún mapa antiguo
    field_checked: int  # tramos «comprobado»
    without_priority: int  # tramos sin prioridad de red calculada
    priority_note: str = CLOSING_SENTENCE  # «Orden de revisión, no es gravedad ni dictamen.»

    def __post_init__(self) -> None:
        if self.stretch_count < 1:
            raise InvalidMunicipalReportError("resumen: un informe lleva al menos un tramo")
        if tuple(t for t, _ in self.type_counts) != CONDITION_ORDER:
            raise InvalidMunicipalReportError("resumen: recuento por tipo incompleto")
        if tuple(s for s, _ in self.legal_state_counts) != TRAIL_LEGAL_STATES:
            raise InvalidMunicipalReportError("resumen: recuento por estado incompleto")
        if sum(n for _, n in self.legal_state_counts) != self.stretch_count:
            raise InvalidMunicipalReportError("resumen: los estados no suman los tramos")
        for count in (self.with_historic_map, self.field_checked, self.without_priority):
            if not 0 <= count <= self.stretch_count:
                raise InvalidMunicipalReportError("resumen: recuento fuera de rango")
        if self.priority_note != CLOSING_SENTENCE:
            raise InvalidMunicipalReportError("resumen: la nota de prioridad es la de ADR 0065")


def summarize(stretches: Sequence[ReportStretch]) -> ReportSummary:
    return ReportSummary(
        stretch_count=len(stretches),
        type_counts=tuple(
            (condition, sum(1 for s in stretches if condition in s.conditions))
            for condition in CONDITION_ORDER
        ),
        legal_state_counts=tuple(
            (state, sum(1 for s in stretches if s.evidence.legal_state == state))
            for state in TRAIL_LEGAL_STATES
        ),
        with_historic_map=sum(1 for s in stretches if s.evidence.appears_in_historic_map),
        field_checked=sum(1 for s in stretches if s.field_check == "comprobado"),
        without_priority=sum(1 for s in stretches if s.priority_score is None),
    )


@dataclass(frozen=True)
class Report:
    """Informe de un (destinatario, municipio)."""

    recipient_id: str
    recipient_name: str
    municipality_code: str
    copy_recipient_ids: tuple[str, ...]  # copias informativas (ADR 0105 §5), ordenadas
    stretches: tuple[ReportStretch, ...]  # en orden de revisión; nunca vacío
    summary: ReportSummary

    def __post_init__(self) -> None:
        if not self.recipient_id.strip():
            raise InvalidMunicipalReportError("informe: destinatario vacío")
        problem = text_problem(self.recipient_name)
        if problem is not None:
            raise InvalidMunicipalReportError(f"informe: nombre del destinatario {problem}")
        if not is_municipality_code(self.municipality_code):
            raise InvalidMunicipalReportError("informe: el código INE tiene 5 dígitos")
        if self.recipient_id in self.copy_recipient_ids:
            raise InvalidMunicipalReportError("informe: el principal no va también en copia")
        if tuple(sorted(set(self.copy_recipient_ids))) != self.copy_recipient_ids:
            raise InvalidMunicipalReportError("informe: copias repetidas o desordenadas")
        if not self.stretches:
            raise InvalidMunicipalReportError("informe: sin tramos")
        ids = [s.candidate_id for s in self.stretches]
        if len(set(ids)) != len(ids):
            raise InvalidMunicipalReportError("informe: tramos repetidos")
        if list(self.stretches) != sorted(self.stretches, key=ReportStretch.order_key):
            raise InvalidMunicipalReportError("informe: tramos fuera del orden de revisión")
        if self.summary != summarize(self.stretches):
            raise InvalidMunicipalReportError("informe: el resumen no casa con los tramos")

    @property
    def key(self) -> tuple[str, str]:
        return (self.recipient_id, self.municipality_code)


def build_report(
    recipient_id: str,
    recipient_name: str,
    municipality_code: str,
    copy_recipient_ids: Sequence[str],
    stretches: Sequence[ReportStretch],
) -> Report:
    """Ordena los tramos (orden de revisión), deduce el resumen y valida."""
    ordered = tuple(sorted(stretches, key=ReportStretch.order_key))
    return Report(
        recipient_id=recipient_id,
        recipient_name=recipient_name,
        municipality_code=municipality_code,
        copy_recipient_ids=tuple(sorted(set(copy_recipient_ids))),
        stretches=ordered,
        summary=summarize(ordered),
    )


def with_field_check(report: Report, checks: dict[str, FieldCheck]) -> Report:
    """Copia del informe con el estado de comprobación de los tramos que figuran en `checks`
    (por `candidate_id`); el resto queda como estaba. Un id que no es del informe falla."""
    known = {s.candidate_id for s in report.stretches}
    if not set(checks) <= known:
        raise InvalidMunicipalReportError("comprobación: hay tramos que no son del informe")
    stretches = tuple(
        replace(s, field_check=checks.get(s.candidate_id, s.field_check)) for s in report.stretches
    )
    return replace(report, stretches=stretches, summary=summarize(stretches))


@dataclass(frozen=True)
class ReportIndexEntry:
    municipality_code: str
    stretch_count: int

    def __post_init__(self) -> None:
        if not is_municipality_code(self.municipality_code):
            raise InvalidMunicipalReportError("índice: el código INE tiene 5 dígitos")
        if self.stretch_count < 1:
            raise InvalidMunicipalReportError("índice: una entrada lleva al menos un tramo")


@dataclass(frozen=True)
class ReportIndex:
    """Índice de los informes de un destinatario: una entrada por municipio, por código."""

    recipient_id: str
    recipient_name: str
    entries: tuple[ReportIndexEntry, ...]

    def __post_init__(self) -> None:
        if not self.entries:
            raise InvalidMunicipalReportError("índice: sin entradas")
        codes = [e.municipality_code for e in self.entries]
        if codes != sorted(set(codes)):
            raise InvalidMunicipalReportError("índice: municipios repetidos o desordenados")

    @property
    def total_stretches(self) -> int:
        return sum(e.stretch_count for e in self.entries)


def build_indexes(reports: Sequence[Report]) -> tuple[ReportIndex, ...]:
    """Un índice por destinatario, por `recipient_id`. Dos informes con la misma clave
    (destinatario, municipio) fallan."""
    keys = [r.key for r in reports]
    if len(set(keys)) != len(keys):
        raise InvalidMunicipalReportError("índice: dos informes del mismo destinatario y municipio")
    names: dict[str, str] = {}
    grouped: dict[str, list[ReportIndexEntry]] = {}
    for report in reports:
        if names.setdefault(report.recipient_id, report.recipient_name) != report.recipient_name:
            raise InvalidMunicipalReportError("índice: un destinatario con dos nombres")
        grouped.setdefault(report.recipient_id, []).append(
            ReportIndexEntry(report.municipality_code, report.summary.stretch_count)
        )
    return tuple(
        ReportIndex(
            recipient_id=rid,
            recipient_name=names[rid],
            entries=tuple(sorted(grouped[rid], key=lambda e: e.municipality_code)),
        )
        for rid in sorted(grouped)
    )

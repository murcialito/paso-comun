"""Exportación de decisiones del backoffice e importación a `curated/` — historia #418.

Desarrolla el §5 del ADR 0078 y consume `exportacion@1` (ADR 0089 §5): el fichero que da
`GET /api/exportar` del Worker de revisión. Cada decisión exportada se convierte en una
`CandidateReview` de `revisiones/<alias>.json` (formato de #237) y se fusiona con lo que ya
hay por instante (ADR de #418, ADR 0094).

El fichero nunca trae notas: en `curated/` (público) solo queda el texto fijo
`BACKOFFICE_NOTE_TEMPLATE` con el `decision_id`. Los mensajes de error nombran campos,
posiciones y `candidate_id` ya validados; nunca un valor rechazado. Solo stdlib.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, get_args

from parcel_intel.domain.candidate_review import (
    CANDIDATE_TIEBREAKERS,
    CandidateReview,
    ReviewMode,
    is_candidate_id,
    is_sha256,
)
from parcel_intel.domain.human_review import github_user_key, is_github_user

EXPORT_SCHEMA = "exportacion@1"
BACKOFFICE_NOTE_TEMPLATE = "Motivo en el registro privado del backoffice (decisión {decision_id})."
NOT_EXPORTED_REASONS: tuple[str, ...] = (
    "dudoso",
    "una_sola_decision",
    "disputa_sin_desempate",
    "huella_caducada",
    "fuera_del_indice",
    "inconsistente",
)
"""El mismo orden y conjunto que `MOTIVOS` de `infra/revision-worker/src/decisiones.js`
(un test los compara)."""

DECISION_ID_RE = re.compile(r"[0-9a-f]{16}")
MUNICIPALITY_RE = re.compile(r"[0-9]{5}")

ExportDecisionValue = Literal["aprobado", "rechazado"]  # «dudoso» no se exporta (ADR 0078 §4)
ExportRegime = Literal["doble", "transicion"]
ImportOutcome = Literal["nueva", "actualizada", "sin_cambios", "conservada"]


class InvalidBackofficeExportError(ValueError):
    """La exportación no cumple sus invariantes. El mensaje nombra campos, posiciones y
    `candidate_id` ya validados; nunca el valor rechazado."""


def is_decision_id(value: object) -> bool:
    return isinstance(value, str) and DECISION_ID_RE.fullmatch(value) is not None


def _is_utc_second(value: object) -> bool:
    return (
        isinstance(value, datetime) and value.utcoffset() == timedelta(0) and value.microsecond == 0
    )


def _is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


@dataclass(frozen=True)
class ExportedDecision:
    """Una decisión de `exportacion@1`: `{candidate_id, candidate_sha256, decision, revisora,
    decidido_en, decision_id, modalidad}`."""

    candidate_id: str  # 16 hex
    candidate_sha256: str  # 64 hex
    decision: ExportDecisionValue
    reviewer: str  # alias: usuario de GitHub o `pc-<n>`
    decided_at: datetime  # UTC, sin microsegundos
    decision_id: str  # 16 hex
    mode: ReviewMode

    def __post_init__(self) -> None:
        if not is_candidate_id(self.candidate_id):
            raise InvalidBackofficeExportError("decisión: candidate_id no cumple ^[0-9a-f]{16}$")
        where = self.candidate_id
        if not is_sha256(self.candidate_sha256):
            raise InvalidBackofficeExportError(f"{where}: candidate_sha256 no son 64 hex")
        if self.decision not in get_args(ExportDecisionValue):
            raise InvalidBackofficeExportError(f"{where}: decision no reconocida")
        if not is_github_user(self.reviewer):
            raise InvalidBackofficeExportError(f"{where}: revisora no es un alias válido")
        if not _is_utc_second(self.decided_at):
            raise InvalidBackofficeExportError(f"{where}: decidido_en debe ser un instante UTC")
        if not is_decision_id(self.decision_id):
            raise InvalidBackofficeExportError(f"{where}: decision_id no cumple ^[0-9a-f]{{16}}$")
        if self.mode not in get_args(ReviewMode):
            raise InvalidBackofficeExportError(f"{where}: modalidad no reconocida")


@dataclass(frozen=True)
class ExportSummary:
    """`resumen` de la exportación; `not_exported` va en el orden de `NOT_EXPORTED_REASONS`."""

    candidates_with_decisions: int
    exported_candidates: int
    exported_decisions: int
    not_exported: tuple[tuple[str, int], ...]

    def __post_init__(self) -> None:
        for name, value in (
            ("candidatos_con_decisiones", self.candidates_with_decisions),
            ("candidatos_exportados", self.exported_candidates),
            ("decisiones_exportadas", self.exported_decisions),
        ):
            if not _is_count(value):
                raise InvalidBackofficeExportError(f"resumen: {name} debe ser un entero >= 0")
        if tuple(reason for reason, _ in self.not_exported) != NOT_EXPORTED_REASONS:
            raise InvalidBackofficeExportError(
                "resumen: no_exportados no tiene los motivos esperados"
            )
        for reason, count in self.not_exported:
            if not _is_count(count):
                raise InvalidBackofficeExportError(
                    f"resumen: no_exportados.{reason} debe ser un entero >= 0"
                )


def _decision_order(decision: ExportedDecision) -> tuple[datetime, str]:
    return (decision.decided_at, github_user_key(decision.reviewer))


def _check_mode(candidate_id: str, group: Sequence[ExportedDecision], regime: str) -> None:
    """Coherencia de `modalidad` con las decisiones de su candidato (la tabla de `reconcile`)."""
    modes = {d.mode for d in group}
    if len(modes) != 1:
        raise InvalidBackofficeExportError(
            f"{candidate_id}: las decisiones del candidato tienen modalidades distintas"
        )
    (mode,) = modes
    ordered = sorted(group, key=_decision_order)
    if mode == "simple":
        if len(ordered) != 1:
            raise InvalidBackofficeExportError(f"{candidate_id}: simple con más de una decisión")
        if regime != "transicion":
            raise InvalidBackofficeExportError(f"{candidate_id}: simple con régimen doble")
    elif mode == "doble":
        if len(ordered) != 2:
            raise InvalidBackofficeExportError(
                f"{candidate_id}: doble sin exactamente dos decisiones"
            )
        if ordered[0].decision != ordered[1].decision:
            raise InvalidBackofficeExportError(f"{candidate_id}: doble con decisiones distintas")
    else:
        if len(ordered) != 3:
            raise InvalidBackofficeExportError(
                f"{candidate_id}: desempate sin exactamente tres decisiones"
            )
        first, second, third = ordered
        if first.decision == second.decision:
            raise InvalidBackofficeExportError(f"{candidate_id}: desempate sin disputa previa")
        if github_user_key(third.reviewer) not in CANDIDATE_TIEBREAKERS:
            raise InvalidBackofficeExportError(
                f"{candidate_id}: desempate de alguien fuera de la lista de desempate"
            )
        if not third.decided_at > second.decided_at:
            raise InvalidBackofficeExportError(
                f"{candidate_id}: el desempate debe ser posterior a las dos en disputa"
            )


@dataclass(frozen=True)
class BackofficeExport:
    """Una `exportacion@1` entera, ya validada como conjunto."""

    municipality_code: str  # 5 dígitos
    exported_at: datetime  # UTC
    regime: ExportRegime
    decisions: tuple[ExportedDecision, ...]
    summary: ExportSummary

    def __post_init__(self) -> None:
        if not isinstance(self.municipality_code, str) or not MUNICIPALITY_RE.fullmatch(
            self.municipality_code
        ):
            raise InvalidBackofficeExportError("municipio no es un código INE de 5 dígitos")
        if not _is_utc_second(self.exported_at):
            raise InvalidBackofficeExportError("exportado_en debe ser un instante UTC")
        if self.regime not in get_args(ExportRegime):
            raise InvalidBackofficeExportError("regimen no reconocido")
        groups: dict[str, list[ExportedDecision]] = {}
        seen: set[tuple[str, str]] = set()
        for decision in self.decisions:
            key = (decision.candidate_id, github_user_key(decision.reviewer))
            if key in seen:
                raise InvalidBackofficeExportError(
                    f"{decision.candidate_id}: decisión repetida de la misma revisora"
                )
            seen.add(key)
            if decision.decided_at > self.exported_at:
                raise InvalidBackofficeExportError(
                    f"{decision.candidate_id}: decidido_en posterior a exportado_en"
                )
            groups.setdefault(decision.candidate_id, []).append(decision)
        summary = self.summary
        if summary.exported_decisions != len(self.decisions):
            raise InvalidBackofficeExportError(
                "resumen: decisiones_exportadas no cuadra con decisiones"
            )
        if summary.exported_candidates != len(groups):
            raise InvalidBackofficeExportError(
                "resumen: candidatos_exportados no cuadra con decisiones"
            )
        not_exported = sum(count for _, count in summary.not_exported)
        if summary.candidates_with_decisions < summary.exported_candidates + not_exported:
            raise InvalidBackofficeExportError(
                "resumen: candidatos_con_decisiones no cuadra con los exportados y no exportados"
            )
        for candidate_id in sorted(groups):
            _check_mode(candidate_id, groups[candidate_id], self.regime)


def backoffice_note(decision_id: str) -> str:
    """Texto fijo de `review_note` (ADR 0078 §5) para una decisión del backoffice."""
    if not is_decision_id(decision_id):
        raise InvalidBackofficeExportError("decision_id no cumple ^[0-9a-f]{16}$")
    return BACKOFFICE_NOTE_TEMPLATE.format(decision_id=decision_id)


def to_candidate_review(decision: ExportedDecision) -> CandidateReview:
    """La decisión como entrada de `revisiones/<alias>.json`: nota fija en todo `rechazado` y
    en las decisiones de un desempate; ninguna en el resto."""
    rejected = decision.decision == "rechazado"
    note = (
        backoffice_note(decision.decision_id) if rejected or decision.mode == "desempate" else None
    )
    return CandidateReview(
        candidate_id=decision.candidate_id,
        status="rejected" if rejected else "approved",
        reviewed_by=decision.reviewer,
        reviewed_at=decision.decided_at,
        review_note=note,
        candidate_sha256=decision.candidate_sha256,
        origin="por_revisora",
    )


@dataclass(frozen=True)
class ReviewerFile:
    """Contenido de `revisiones/<reviewer>.json`: revisiones `por_revisora` de esa persona."""

    reviewer: str  # nombre exacto del fichero, sin `.json`
    reviews: tuple[CandidateReview, ...]  # por candidate_id

    def __post_init__(self) -> None:
        if not is_github_user(self.reviewer):
            raise InvalidBackofficeExportError("revisiones/: nombre de fichero no válido")
        ids = [r.candidate_id for r in self.reviews]
        if ids != sorted(set(ids)):
            raise InvalidBackofficeExportError(
                "revisiones/: las revisiones van por candidate_id, sin repetir"
            )
        for review in self.reviews:
            if review.origin != "por_revisora" or review.reviewed_by != self.reviewer:
                raise InvalidBackofficeExportError(
                    f"{review.candidate_id}: revisión de otra persona u origen en el fichero"
                )


@dataclass(frozen=True)
class MergedReviewerFile:
    file: ReviewerFile
    outcomes: tuple[tuple[str, ImportOutcome], ...]  # (candidate_id, resultado), por candidate_id
    changed: bool  # alguna nueva o actualizada


def _same(a: CandidateReview, b: CandidateReview) -> bool:
    return (
        a.status == b.status
        and a.reviewed_at == b.reviewed_at
        and a.candidate_sha256 == b.candidate_sha256
        and a.review_note == b.review_note
    )


def merge_reviewer_file(
    reviewer: str,
    existing: Sequence[CandidateReview],
    imported: Sequence[CandidateReview],
) -> MergedReviewerFile:
    """Fusiona lo importado para `reviewer` con su fichero (CA6 de #418): sin entrada →
    `nueva`; igual (estado, instante, huella y nota) → `sin_cambios`; distinta y anterior →
    `actualizada`; distinta y posterior → `conservada`; distinta con el mismo instante →
    `InvalidBackofficeExportError`. Las entradas de otros candidatos pasan tal cual."""
    by_id = {r.candidate_id: r for r in existing}
    outcomes: list[tuple[str, ImportOutcome]] = []
    for review in sorted(imported, key=lambda r: r.candidate_id):
        current = by_id.get(review.candidate_id)
        if current is None:
            by_id[review.candidate_id] = review
            outcomes.append((review.candidate_id, "nueva"))
            continue
        if _same(current, review):
            outcomes.append((review.candidate_id, "sin_cambios"))
            continue
        assert current.reviewed_at is not None and review.reviewed_at is not None
        if current.reviewed_at < review.reviewed_at:
            by_id[review.candidate_id] = review
            outcomes.append((review.candidate_id, "actualizada"))
        elif current.reviewed_at > review.reviewed_at:
            outcomes.append((review.candidate_id, "conservada"))
        else:
            raise InvalidBackofficeExportError(
                f"{review.candidate_id}: entrada de revisiones/ distinta con el mismo instante "
                "que la exportada"
            )
    file = ReviewerFile(reviewer, tuple(by_id[k] for k in sorted(by_id)))
    changed = any(outcome in ("nueva", "actualizada") for _, outcome in outcomes)
    return MergedReviewerFile(file, tuple(outcomes), changed)

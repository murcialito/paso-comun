"""Exportación de decisiones de indicios del backoffice e importación a
`curated/indicios/` — historia #566, ADR de #513 (§6 y §9), que aplica el patrón de #418.

Consume `exportacion_indicios@1` (el fichero que da `GET /api/indicios/exportar`, #564). Cada
decisión exportada se convierte en una `IndicioReview` de `revisiones/<alias>.json` (formato de
#565) y se fusiona con lo que ya hay por instante. El fichero nunca trae notas: en `curated/`
(público) solo queda el texto fijo `BACKOFFICE_NOTE_TEMPLATE` con el `decision_id`.

Los mensajes de error nombran campos, posiciones y `tramo_id` ya validados; nunca un valor
rechazado. Lo común con los candidatos vive en `review_import.py`. Solo stdlib.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final, get_args

from parcel_intel.domain.backoffice_export import (
    BACKOFFICE_NOTE_TEMPLATE,
    MUNICIPALITY_RE,
    ExportDecisionValue,
    ExportRegime,
    is_decision_id,
)
from parcel_intel.domain.candidate_review import is_sha256
from parcel_intel.domain.human_review import github_user_key, is_github_user
from parcel_intel.domain.indicio_review import (
    IndicioQualifier,
    IndicioRejectionReason,
    IndicioReview,
    is_tramo_id,
    qualifiers_problem,
    rejection_reason_problem,
)
from parcel_intel.domain.review_import import (
    ImportOutcome,
    InvalidReviewImportError,
    check_export_group,
    check_export_mode,  # noqa: F401  (reexportado: lo comprueba el CA8 de #566)
    is_count,
    is_utc_second,
    merge_by_instant,
)
from parcel_intel.domain.review_resolution import ReviewMode

INDICIO_EXPORT_SCHEMA: Final = "exportacion_indicios@1"
INDICIO_NOT_EXPORTED_REASONS: Final[tuple[str, ...]] = (
    "una_sola_decision",
    "disputa_sin_desempate",
    "huella_caducada",
    "fuera_del_indice",
    "inconsistente",
)
"""El mismo orden y conjunto que `MOTIVOS_INDICIOS` de `infra/revision-worker/src/colecciones.js`
(un test los compara): los de los candidatos sin `dudoso`."""


class InvalidIndicioExportError(ValueError):
    """La exportación de indicios no cumple sus invariantes. El mensaje nombra campos,
    posiciones y `tramo_id` ya validados; nunca el valor rechazado."""


@dataclass(frozen=True)
class ExportedIndicioDecision:
    """Una decisión de `exportacion_indicios@1`: `{tramo_id, tramo_sha256, decision, revisora,
    decidido_en, decision_id, modalidad}`."""

    tramo_id: str
    tramo_sha256: str  # 64 hex
    decision: ExportDecisionValue
    reviewer: str  # alias: usuario de GitHub o `pc-<n>`
    decided_at: datetime  # UTC, sin microsegundos
    decision_id: str  # 16 hex
    mode: ReviewMode
    # Calificativos de la aprobación (#760, ADR 0134 §7): solo con `aprobado`.
    qualifiers: tuple[IndicioQualifier, ...] = ()
    # Motivo de lista cerrada del rechazo (#1047): clave opcional, solo con `rechazado`.
    rejection_reason: IndicioRejectionReason | None = None

    def __post_init__(self) -> None:
        if not is_tramo_id(self.tramo_id):
            raise InvalidIndicioExportError(
                "decisión: tramo_id no cumple el formato de id de tramo"
            )
        where = self.tramo_id
        if not is_sha256(self.tramo_sha256):
            raise InvalidIndicioExportError(f"{where}: tramo_sha256 no son 64 hex")
        if self.decision not in get_args(ExportDecisionValue):
            raise InvalidIndicioExportError(f"{where}: decision no reconocida")
        if not is_github_user(self.reviewer):
            raise InvalidIndicioExportError(f"{where}: revisora no es un alias válido")
        if not is_utc_second(self.decided_at):
            raise InvalidIndicioExportError(f"{where}: decidido_en debe ser un instante UTC")
        if not is_decision_id(self.decision_id):
            raise InvalidIndicioExportError(f"{where}: decision_id no cumple ^[0-9a-f]{{16}}$")
        if self.mode not in get_args(ReviewMode):
            raise InvalidIndicioExportError(f"{where}: modalidad no reconocida")
        problem = qualifiers_problem(self.qualifiers, self.decision == "aprobado")
        if problem is not None:
            raise InvalidIndicioExportError(f"{where}: {problem}")
        problem = rejection_reason_problem(self.rejection_reason, self.decision == "rechazado")
        if problem is not None:
            raise InvalidIndicioExportError(f"{where}: {problem}")


@dataclass(frozen=True)
class IndicioExportSummary:
    """`resumen`; `not_exported` va en el orden de `INDICIO_NOT_EXPORTED_REASONS`."""

    tramos_with_decisions: int
    exported_tramos: int
    exported_decisions: int
    not_exported: tuple[tuple[str, int], ...]

    def __post_init__(self) -> None:
        for name, value in (
            ("tramos_con_decisiones", self.tramos_with_decisions),
            ("tramos_exportados", self.exported_tramos),
            ("decisiones_exportadas", self.exported_decisions),
        ):
            if not is_count(value):
                raise InvalidIndicioExportError(f"resumen: {name} debe ser un entero >= 0")
        if tuple(reason for reason, _ in self.not_exported) != INDICIO_NOT_EXPORTED_REASONS:
            raise InvalidIndicioExportError("resumen: no_exportados no tiene los motivos esperados")
        for reason, count in self.not_exported:
            if not is_count(count):
                raise InvalidIndicioExportError(
                    f"resumen: no_exportados.{reason} debe ser un entero >= 0"
                )


def _check_mode(tramo_id: str, group: Sequence[ExportedIndicioDecision], regime: str) -> None:
    try:
        check_export_group(tramo_id, group, regime, noun="tramo")
    except InvalidReviewImportError as error:
        raise InvalidIndicioExportError(str(error)) from error


@dataclass(frozen=True)
class IndicioBackofficeExport:
    """Una `exportacion_indicios@1` entera, ya validada como conjunto."""

    municipality_code: str  # 5 dígitos
    exported_at: datetime  # UTC
    regime: ExportRegime
    decisions: tuple[ExportedIndicioDecision, ...]
    summary: IndicioExportSummary

    def __post_init__(self) -> None:
        if not isinstance(self.municipality_code, str) or not MUNICIPALITY_RE.fullmatch(
            self.municipality_code
        ):
            raise InvalidIndicioExportError("municipio no es un código INE de 5 dígitos")
        if not is_utc_second(self.exported_at):
            raise InvalidIndicioExportError("exportado_en debe ser un instante UTC")
        if self.regime not in get_args(ExportRegime):
            raise InvalidIndicioExportError("regimen no reconocido")
        groups: dict[str, list[ExportedIndicioDecision]] = {}
        seen: set[tuple[str, str]] = set()
        for decision in self.decisions:
            key = (decision.tramo_id, github_user_key(decision.reviewer))
            if key in seen:
                raise InvalidIndicioExportError(
                    f"{decision.tramo_id}: decisión repetida de la misma revisora"
                )
            seen.add(key)
            if decision.decided_at > self.exported_at:
                raise InvalidIndicioExportError(
                    f"{decision.tramo_id}: decidido_en posterior a exportado_en"
                )
            groups.setdefault(decision.tramo_id, []).append(decision)
        summary = self.summary
        if summary.exported_decisions != len(self.decisions):
            raise InvalidIndicioExportError(
                "resumen: decisiones_exportadas no cuadra con decisiones"
            )
        if summary.exported_tramos != len(groups):
            raise InvalidIndicioExportError("resumen: tramos_exportados no cuadra con decisiones")
        not_exported = sum(count for _, count in summary.not_exported)
        if summary.tramos_with_decisions < summary.exported_tramos + not_exported:
            raise InvalidIndicioExportError(
                "resumen: tramos_con_decisiones no cuadra con los exportados y no exportados"
            )
        for tramo_id in sorted(groups):
            _check_mode(tramo_id, groups[tramo_id], self.regime)


def indicio_backoffice_note(decision_id: str) -> str:
    """Texto fijo de `review_note` (ADR 0078 §5) para una decisión del backoffice."""
    if not is_decision_id(decision_id):
        raise InvalidIndicioExportError("decision_id no cumple ^[0-9a-f]{16}$")
    return BACKOFFICE_NOTE_TEMPLATE.format(decision_id=decision_id)


def to_indicio_review(decision: ExportedIndicioDecision, indicio: str) -> IndicioReview:
    """La decisión como entrada de `revisiones/<alias>.json`: nota fija en todo `rechazado` y
    en las decisiones de un desempate; ninguna en el resto. `indicio` es el id público del
    indicio de la feature publicada de hoy."""
    rejected = decision.decision == "rechazado"
    note = (
        indicio_backoffice_note(decision.decision_id)
        if rejected or decision.mode == "desempate"
        else None
    )
    return IndicioReview(
        tramo_id=decision.tramo_id,
        indicio=indicio,
        status="rejected" if rejected else "approved",
        reviewed_by=decision.reviewer,
        reviewed_at=decision.decided_at,
        indicio_sha256=decision.tramo_sha256,
        review_note=note,
        qualifiers=decision.qualifiers,
        rejection_reason=decision.rejection_reason,
    )


@dataclass(frozen=True)
class IndicioReviewerFile:
    """Contenido de `revisiones/<reviewer>.json`: revisiones de esa persona, por `tramo`."""

    reviewer: str  # nombre exacto del fichero, sin `.json`
    reviews: tuple[IndicioReview, ...]

    def __post_init__(self) -> None:
        if not is_github_user(self.reviewer):
            raise InvalidIndicioExportError("revisiones/: nombre de fichero no válido")
        ids = [r.tramo_id for r in self.reviews]
        if ids != sorted(set(ids)):
            raise InvalidIndicioExportError(
                "revisiones/: las revisiones van por tramo, sin repetir"
            )
        for review in self.reviews:
            if review.reviewed_by != self.reviewer:
                raise InvalidIndicioExportError(
                    f"{review.tramo_id}: revisión de otra persona en el fichero"
                )


@dataclass(frozen=True)
class MergedIndicioReviewerFile:
    file: IndicioReviewerFile
    outcomes: tuple[tuple[str, ImportOutcome], ...]  # (tramo_id, resultado), por tramo
    changed: bool  # alguna nueva o actualizada


def _same(a: IndicioReview, b: IndicioReview) -> bool:
    return (
        a.status == b.status
        and a.reviewed_at == b.reviewed_at
        and a.indicio_sha256 == b.indicio_sha256
        and a.review_note == b.review_note
        and a.qualifiers == b.qualifiers
        and a.rejection_reason == b.rejection_reason
    )


def merge_indicio_reviewer_file(
    reviewer: str,
    existing: Sequence[IndicioReview],
    imported: Sequence[IndicioReview],
) -> MergedIndicioReviewerFile:
    """Fusiona lo importado para `reviewer` con su fichero (CA4 de #566): sin entrada →
    `nueva`; igual (estado, instante, huella y nota) → `sin_cambios`; distinta y
    anterior → `actualizada`; distinta y posterior → `conservada`; distinta con el mismo
    instante → `InvalidIndicioExportError`. Las entradas de otros tramos pasan tal cual."""
    try:
        reviews, outcomes = merge_by_instant(
            existing,
            imported,
            key=lambda r: r.tramo_id,
            instant=lambda r: r.reviewed_at,
            same=_same,
        )
    except InvalidReviewImportError as error:
        raise InvalidIndicioExportError(str(error)) from error
    file = IndicioReviewerFile(reviewer, reviews)
    changed = any(outcome in ("nueva", "actualizada") for _, outcome in outcomes)
    return MergedIndicioReviewerFile(file, outcomes, changed)

"""Importación de decisiones de franjas del backoffice a `curated/franjas/` — historia #775, ADR
de #769 (hija E), que aplica el patrón de #566 sobre lo común de `review_import.py`.

Consume `exportacion_franjas@1` (el fichero que da `GET /api/franjas/exportar`, #773). Cada
decisión exportada se convierte en una `StripReview` de `revisiones/<alias>.json` (formato de #534)
y se fusiona con lo que ya hay por instante. El fichero nunca trae notas: en `curated/` (público)
solo queda el texto fijo `BACKOFFICE_NOTE_TEMPLATE` con el `decision_id`.

Los mensajes nombran campos, posiciones y `franja_id` ya validados; nunca un valor rechazado.
Solo stdlib.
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
from parcel_intel.domain.review_import import (
    ImportOutcome,
    InvalidReviewImportError,
    check_export_mode,
    is_count,
    is_utc_second,
    merge_by_instant,
)
from parcel_intel.domain.review_resolution import ReviewMode
from parcel_intel.domain.strip_package import STRIP_ID_RE, STRIP_ITEM_ID_RE, WITHDRAWN_STRIP_ID_RE
from parcel_intel.domain.strip_review import StripReview
from parcel_intel.domain.withdrawn_strip_review import (
    InvalidWithdrawnStripReviewError,
    WithdrawnStripReview,
)

STRIP_EXPORT_SCHEMA: Final = "exportacion_franjas@1"
STRIP_NOT_EXPORTED_REASONS: Final[tuple[str, ...]] = (
    "una_sola_decision",
    "disputa_sin_desempate",
    "huella_caducada",
    "fuera_del_indice",
    "inconsistente",
)
"""El mismo orden y conjunto que `MOTIVOS_INDICIOS` de `infra/revision-worker/src/colecciones.js`,
que `franjas` comparte."""


class InvalidStripExportError(ValueError):
    """La exportación de franjas no cumple sus invariantes. El mensaje nombra campos,
    posiciones y `franja_id` ya validados; nunca el valor rechazado."""


def is_strip_id(value: object) -> bool:
    """Un id de franja (`<señal>/<pieza>`)."""
    return isinstance(value, str) and STRIP_ID_RE.fullmatch(value) is not None


def is_withdrawn_strip_id(value: object) -> bool:
    """Un id de trozo retirado (`retirado/<pieza>/<k>`, #785)."""
    return isinstance(value, str) and WITHDRAWN_STRIP_ID_RE.fullmatch(value) is not None


def is_strip_item_id(value: object) -> bool:
    """Un id de franja o de trozo retirado: los dos viven en la colección `franjas`."""
    return isinstance(value, str) and STRIP_ITEM_ID_RE.fullmatch(value) is not None


@dataclass(frozen=True)
class ExportedStripDecision:
    """Una decisión de `exportacion_franjas@1`: `{franja_id, franja_sha256, decision, revisora,
    decidido_en, decision_id, modalidad}`."""

    franja_id: str  # `<señal>/<pieza>` o `retirado/<pieza>/<k>` (#785)
    franja_sha256: str  # 64 hex
    decision: ExportDecisionValue
    reviewer: str
    decided_at: datetime  # UTC, sin microsegundos
    decision_id: str  # 16 hex
    mode: ReviewMode

    def __post_init__(self) -> None:
        if not is_strip_item_id(self.franja_id):
            raise InvalidStripExportError(
                "decisión: franja_id no cumple el formato de id de franja"
            )
        where = self.franja_id
        if not is_sha256(self.franja_sha256):
            raise InvalidStripExportError(f"{where}: franja_sha256 no son 64 hex")
        if self.decision not in get_args(ExportDecisionValue):
            raise InvalidStripExportError(f"{where}: decision no reconocida")
        if not is_github_user(self.reviewer):
            raise InvalidStripExportError(f"{where}: revisora no es un alias válido")
        if not is_utc_second(self.decided_at):
            raise InvalidStripExportError(f"{where}: decidido_en debe ser un instante UTC")
        if not is_decision_id(self.decision_id):
            raise InvalidStripExportError(f"{where}: decision_id no cumple ^[0-9a-f]{{16}}$")
        if self.mode not in get_args(ReviewMode):
            raise InvalidStripExportError(f"{where}: modalidad no reconocida")

    @property
    def is_withdrawn(self) -> bool:
        """La decisión es sobre un trozo retirado (`retirado/<pieza>/<k>`), no sobre una franja."""
        return is_withdrawn_strip_id(self.franja_id)

    @property
    def signal(self) -> str:
        return self.franja_id.split("/", 1)[0]

    @property
    def piece_id(self) -> str:
        return self.franja_id.split("/")[1]

    @property
    def ordinal(self) -> int:
        """Ordinal `k` de un trozo retirado; las franjas no lo tienen."""
        if not self.is_withdrawn:
            raise InvalidStripExportError(f"{self.franja_id}: una franja no tiene ordinal")
        return int(self.franja_id.rsplit("/", 1)[1])


@dataclass(frozen=True)
class StripExportSummary:
    """`resumen`; `not_exported` va en el orden de `STRIP_NOT_EXPORTED_REASONS`."""

    strips_with_decisions: int
    exported_strips: int
    exported_decisions: int
    not_exported: tuple[tuple[str, int], ...]

    def __post_init__(self) -> None:
        for name, value in (
            ("franjas_con_decisiones", self.strips_with_decisions),
            ("franjas_exportadas", self.exported_strips),
            ("decisiones_exportadas", self.exported_decisions),
        ):
            if not is_count(value):
                raise InvalidStripExportError(f"resumen: {name} debe ser un entero >= 0")
        if tuple(reason for reason, _ in self.not_exported) != STRIP_NOT_EXPORTED_REASONS:
            raise InvalidStripExportError("resumen: no_exportados no tiene los motivos esperados")
        for reason, count in self.not_exported:
            if not is_count(count):
                raise InvalidStripExportError(
                    f"resumen: no_exportados.{reason} debe ser un entero >= 0"
                )


def _check_mode(franja_id: str, group: Sequence[ExportedStripDecision], regime: str) -> None:
    try:
        check_export_mode(franja_id, group, regime, noun="franja")
    except InvalidReviewImportError as error:
        raise InvalidStripExportError(str(error)) from error


@dataclass(frozen=True)
class StripBackofficeExport:
    """Una `exportacion_franjas@1` entera, ya validada como conjunto."""

    municipality_code: str
    exported_at: datetime
    regime: ExportRegime
    decisions: tuple[ExportedStripDecision, ...]
    summary: StripExportSummary

    def __post_init__(self) -> None:
        if not isinstance(self.municipality_code, str) or not MUNICIPALITY_RE.fullmatch(
            self.municipality_code
        ):
            raise InvalidStripExportError("municipio no es un código INE de 5 dígitos")
        if not is_utc_second(self.exported_at):
            raise InvalidStripExportError("exportado_en debe ser un instante UTC")
        if self.regime not in get_args(ExportRegime):
            raise InvalidStripExportError("regimen no reconocido")
        groups: dict[str, list[ExportedStripDecision]] = {}
        seen: set[tuple[str, str]] = set()
        for decision in self.decisions:
            key = (decision.franja_id, github_user_key(decision.reviewer))
            if key in seen:
                raise InvalidStripExportError(
                    f"{decision.franja_id}: decisión repetida de la misma revisora"
                )
            seen.add(key)
            if decision.decided_at > self.exported_at:
                raise InvalidStripExportError(
                    f"{decision.franja_id}: decidido_en posterior a exportado_en"
                )
            groups.setdefault(decision.franja_id, []).append(decision)
        summary = self.summary
        if summary.exported_decisions != len(self.decisions):
            raise InvalidStripExportError("resumen: decisiones_exportadas no cuadra con decisiones")
        if summary.exported_strips != len(groups):
            raise InvalidStripExportError("resumen: franjas_exportadas no cuadra con decisiones")
        not_exported = sum(count for _, count in summary.not_exported)
        if summary.strips_with_decisions < summary.exported_strips + not_exported:
            raise InvalidStripExportError(
                "resumen: franjas_con_decisiones no cuadra con las exportadas y no exportadas"
            )
        for franja_id in sorted(groups):
            _check_mode(franja_id, groups[franja_id], self.regime)


def strip_backoffice_note(decision_id: str) -> str:
    """Texto fijo de `review_note` (ADR 0078 §5) para una decisión del backoffice."""
    if not is_decision_id(decision_id):
        raise InvalidStripExportError("decision_id no cumple ^[0-9a-f]{16}$")
    return BACKOFFICE_NOTE_TEMPLATE.format(decision_id=decision_id)


def _note(decision: ExportedStripDecision) -> str | None:
    """Nota fija en todo `rechazado` y en las decisiones de un desempate; ninguna en el resto."""
    if decision.decision == "rechazado" or decision.mode == "desempate":
        return strip_backoffice_note(decision.decision_id)
    return None


def to_strip_review(decision: ExportedStripDecision) -> StripReview:
    """La decisión como entrada de `revisiones/<alias>.json`: nota fija en todo `rechazado` y en
    las decisiones de un desempate; ninguna en el resto."""
    rejected = decision.decision == "rechazado"
    note = _note(decision)
    return StripReview(
        signal=decision.signal,  # type: ignore[arg-type]  # validada por STRIP_ID_RE
        piece_id=decision.piece_id,
        status="rejected" if rejected else "approved",
        reviewed_by=decision.reviewer,
        reviewed_at=decision.decided_at,
        strip_sha256=decision.franja_sha256,
        review_note=note,
    )


@dataclass(frozen=True)
class StripReviewerFile:
    """Contenido de `revisiones/<reviewer>.json`: revisiones de esa persona, por franja."""

    reviewer: str  # nombre exacto del fichero, sin `.json`
    reviews: tuple[StripReview, ...]

    def __post_init__(self) -> None:
        if not is_github_user(self.reviewer):
            raise InvalidStripExportError("revisiones/: nombre de fichero no válido")
        ids = [r.key for r in self.reviews]
        if ids != sorted(set(ids)):
            raise InvalidStripExportError("revisiones/: las revisiones van por franja, sin repetir")
        for review in self.reviews:
            if review.reviewed_by != self.reviewer:
                raise InvalidStripExportError(
                    f"{review.key}: revisión de otra persona en el fichero"
                )


@dataclass(frozen=True)
class MergedStripReviewerFile:
    file: StripReviewerFile
    outcomes: tuple[tuple[str, ImportOutcome], ...]  # (franja_id, resultado)
    changed: bool  # alguna nueva o actualizada


def _same(a: StripReview, b: StripReview) -> bool:
    return (
        a.status == b.status
        and a.reviewed_at == b.reviewed_at
        and a.strip_sha256 == b.strip_sha256
        and a.review_note == b.review_note
    )


def merge_strip_reviewer_file(
    reviewer: str,
    existing: Sequence[StripReview],
    imported: Sequence[StripReview],
) -> MergedStripReviewerFile:
    """Fusiona lo importado para `reviewer` con su fichero por (alias, `franja_id`): es la
    `merge_by_instant` de los otros importadores. Las entradas de otras franjas pasan tal cual."""
    try:
        reviews, outcomes = merge_by_instant(
            existing,
            imported,
            key=lambda r: r.key,
            instant=lambda r: r.reviewed_at,
            same=_same,
        )
    except InvalidReviewImportError as error:
        raise InvalidStripExportError(str(error)) from error
    file = StripReviewerFile(reviewer, reviews)
    changed = any(outcome in ("nueva", "actualizada") for _, outcome in outcomes)
    return MergedStripReviewerFile(file, outcomes, changed)


def to_withdrawn_strip_review(decision: ExportedStripDecision) -> WithdrawnStripReview:
    """La decisión sobre un trozo retirado como entrada de `retirados/<alias>.json` (#785,
    ADR 0138 §7): solo pieza y ordinal, la huella y la misma nota fija que las franjas."""
    try:
        return WithdrawnStripReview(
            piece_id=decision.piece_id,
            ordinal=decision.ordinal,
            status="rejected" if decision.decision == "rechazado" else "approved",
            reviewed_by=decision.reviewer,
            reviewed_at=decision.decided_at,
            strip_sha256=decision.franja_sha256,
            review_note=_note(decision),
        )
    except InvalidWithdrawnStripReviewError as error:
        raise InvalidStripExportError(str(error)) from error


@dataclass(frozen=True)
class WithdrawnStripReviewerFile:
    """Contenido de `retirados/<reviewer>.json`: decisiones de esa persona, por trozo."""

    reviewer: str  # nombre exacto del fichero, sin `.json`
    reviews: tuple[WithdrawnStripReview, ...]

    def __post_init__(self) -> None:
        if not is_github_user(self.reviewer):
            raise InvalidStripExportError("retirados/: nombre de fichero no válido")
        keys = [(r.piece_id, r.ordinal) for r in self.reviews]
        if keys != sorted(set(keys)):
            raise InvalidStripExportError("retirados/: las decisiones van por trozo, sin repetir")
        for review in self.reviews:
            if review.reviewed_by != self.reviewer:
                raise InvalidStripExportError(
                    f"{review.key}: revisión de otra persona en el fichero"
                )


@dataclass(frozen=True)
class MergedWithdrawnStripReviewerFile:
    file: WithdrawnStripReviewerFile
    outcomes: tuple[tuple[str, ImportOutcome], ...]  # (retirado/<pieza>/<k>, resultado)
    changed: bool  # alguna nueva o actualizada


def _same_withdrawn(a: WithdrawnStripReview, b: WithdrawnStripReview) -> bool:
    return (
        a.status == b.status
        and a.reviewed_at == b.reviewed_at
        and a.strip_sha256 == b.strip_sha256
        and a.review_note == b.review_note
    )


def merge_withdrawn_strip_reviewer_file(
    reviewer: str,
    existing: Sequence[WithdrawnStripReview],
    imported: Sequence[WithdrawnStripReview],
) -> MergedWithdrawnStripReviewerFile:
    """Como `merge_strip_reviewer_file`, por (alias, `retirado/<pieza>/<k>`)."""
    try:
        reviews, outcomes = merge_by_instant(
            existing,
            imported,
            key=lambda r: r.key,
            instant=lambda r: r.reviewed_at,
            same=_same_withdrawn,
        )
    except InvalidReviewImportError as error:
        raise InvalidStripExportError(str(error)) from error
    file = WithdrawnStripReviewerFile(
        reviewer, tuple(sorted(reviews, key=lambda r: (r.piece_id, r.ordinal)))
    )
    changed = any(outcome in ("nueva", "actualizada") for _, outcome in outcomes)
    return MergedWithdrawnStripReviewerFile(file, outcomes, changed)

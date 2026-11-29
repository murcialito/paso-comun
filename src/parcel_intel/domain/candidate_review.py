"""Revisión humana de cada candidato a corte — historia #168, ADR 0047.

Ningún candidato se publica sin que una persona lo haya mirado. Cada revisión
sigue el mecanismo de los trazados históricos (ADR 0043): `propuesto`,
`aprobado` o `rechazado`, con `reviewed_by`, `reviewed_at` y nota. Una
aprobación vale para lo que vio quien aprobó: la **huella** del candidato
(`candidate_fingerprint`). Si la huella cambia con el mismo `candidate_id`, la
aprobación está **caducada**; si el `candidate_id` deja de existir, la revisión
queda **huérfana**.

Doble revisión independiente (historia #237, ADR que enmienda el 0047): cada
revisora escribe su propio fichero; dos aprobaciones vigentes aprueban, dos
rechazos rechazan, una y una dejan el candidato `en_disputa` hasta que un
desempatador de `CANDIDATE_TIEBREAKERS` lo resuelve con una tercera revisión.
Mientras haya menos de dos revisoras activas (`ReviewerRoster`) vale una sola
revisión («revisión simple»).

La revisión vive en un fichero público de git: los mensajes de error nombran
campos y `candidate_id` (ya validados), nunca el valor rechazado. Solo stdlib.
"""

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal, get_args

from parcel_intel.domain.cut_candidate import CutCandidate, MunicipalCutCandidateReport
from parcel_intel.domain.cut_method import stretch_key
from parcel_intel.domain.historic_trail import ReviewStatus
from parcel_intel.domain.human_review import github_user_key, is_github_user
from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE

MAX_NOTE_LENGTH = 500
FINGERPRINT_DECIMALS = 3

CANDIDATE_ID_RE = re.compile(r"[0-9a-f]{16}")
SHA256_RE = re.compile(r"[0-9a-f]{64}")

EffectiveStatus = Literal["proposed", "approved", "rejected", "stale", "en_disputa"]
ReviewOrigin = Literal["heredada", "por_revisora"]  # revision.json | revisiones/<usuario>.json
ReviewMode = Literal["simple", "doble", "desempate"]
ManifestImageState = Literal["con_imagenes", "sin_imagenes", "tramo_demasiado_largo"]
ImageAvailability = Literal[
    "con_imagenes", "sin_imagenes", "tramo_demasiado_largo", "no_en_manifiesto", "sin_manifiesto"
]


CANDIDATE_TIEBREAKERS: frozenset[str] = frozenset({"murcialito"})
"""Desempatadores (ADR de #237, §Desempate), como claves de `github_user_key`.
Cambiarla exige tocar el ADR: un test comprueba que son el mismo conjunto (CA15)."""


class InvalidCandidateReviewError(ValueError):
    """Una revisión no cumple sus invariantes. El mensaje empieza por el
    `candidate_id` (o «revisión» si el id no es válido) y nunca repite el valor
    rechazado."""


def is_candidate_id(value: object) -> bool:
    return isinstance(value, str) and CANDIDATE_ID_RE.fullmatch(value) is not None


def is_sha256(value: object) -> bool:
    return isinstance(value, str) and SHA256_RE.fullmatch(value) is not None


def note_problem(note: object) -> str | None:
    """Motivo por el que una `review_note` no vale, o `None` si vale. El motivo no
    cita el texto ni la palabra que lo rechaza."""
    if not isinstance(note, str) or not note.strip():
        return "review_note debe ser texto no vacío"
    if len(note) > MAX_NOTE_LENGTH:
        return f"review_note pasa de {MAX_NOTE_LENGTH} caracteres"
    if CADASTRAL_REFERENCE_RE.search(note) or PARCEL_LOCATOR_RE.search(note):
        return "review_note contiene una referencia catastral o un localizador de parcela"
    if banned_words_in(note):
        return "review_note contiene palabras vetadas"
    return None


PROVISIONAL_REVIEW_MARKS = ("de prueba", "provisional")


def is_provisional_review(note: str | None) -> bool:
    """La `review_note` lleva la marca de una revisión de prueba (historia #192): la
    subcadena «de prueba» o «provisional», sin distinguir mayúsculas."""
    if note is None:
        return False
    lowered = note.casefold()
    return any(mark in lowered for mark in PROVISIONAL_REVIEW_MARKS)


@dataclass(frozen=True)
class CandidateReview:
    """Revisión de un candidato tal como la escribió una persona."""

    candidate_id: str  # ^[0-9a-f]{16}$
    status: ReviewStatus
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    review_note: str | None = None
    candidate_sha256: str | None = None  # ^[0-9a-f]{64}$
    origin: ReviewOrigin = "heredada"  # #237: de revision.json o de revisiones/<usuario>.json

    def __post_init__(self) -> None:
        if not is_candidate_id(self.candidate_id):
            raise InvalidCandidateReviewError("revisión: candidate_id no cumple ^[0-9a-f]{16}$")
        if self.status not in get_args(ReviewStatus):
            self._fail("estado de revisión desconocido")
        if self.origin not in get_args(ReviewOrigin):
            self._fail("origen de revisión desconocido")
        if self.origin == "por_revisora" and self.status == "proposed":
            self._fail("una revisión por revisora no puede ser propuesto")
        if self.review_note is not None:
            problem = note_problem(self.review_note)
            if problem is not None:
                self._fail(problem)
        if self.status == "proposed":
            if (
                self.reviewed_by is not None
                or self.reviewed_at is not None
                or self.candidate_sha256 is not None
            ):
                self._fail(
                    "una revisión propuesto no puede llevar reviewed_by, reviewed_at "
                    "ni candidate_sha256"
                )
            return
        label = "aprobado" if self.status == "approved" else "rechazado"
        if not is_github_user(self.reviewed_by):
            self._fail(f"una revisión {label} necesita reviewed_by (usuario de GitHub)")
        if not isinstance(self.reviewed_at, datetime) or self.reviewed_at.tzinfo is None:
            self._fail(f"una revisión {label} necesita reviewed_at con zona horaria")
        if self.candidate_sha256 is not None and not is_sha256(self.candidate_sha256):
            self._fail("candidate_sha256 debe ser 64 hex minúsculas")
        if self.status == "rejected" and self.review_note is None:
            self._fail("una revisión rechazado necesita review_note")
        if self.status == "approved" and self.candidate_sha256 is None:
            self._fail("una revisión aprobado necesita candidate_sha256 (64 hex minúsculas)")

    def _fail(self, reason: str) -> None:
        raise InvalidCandidateReviewError(f"{self.candidate_id}: {reason}")


def _number(value: float) -> float:
    return round(value, FINGERPRINT_DECIMALS) + 0.0


def candidate_fingerprint(candidate: CutCandidate) -> str:
    """Huella del candidato (64 hex), algoritmo del ADR 0047 §3.

    Cubre lo que el `candidate_id` no cubre y que juzga quien revisa: sujeto y fecha
    de su dato, condiciones, señales, confianza y evidencia. Excluye la procedencia
    (fechas y URLs de consulta) y los `discrepancy_ids`."""
    source = candidate.subject.source
    signals = sorted(candidate.signals, key=lambda s: s.signal.identifier)
    payload = {
        "candidato": candidate.candidate_id,
        "metodo": [candidate.method.identifier, candidate.method.version],
        "municipio": candidate.municipality_code,
        "sujeto": [
            source.kind,
            candidate.subject.trail_id,
            source.data_date.isoformat() if source.data_date is not None else None,
        ],
        "tramo": stretch_key(candidate.stretch),
        "condiciones": list(candidate.conditions),
        "senales": [
            [
                s.signal.identifier,
                s.signal.version,
                s.signal.condition,
                _number(s.support_fraction),
                _number(s.no_data_fraction),
            ]
            for s in signals
        ],
        "confianza": _number(candidate.confidence),
        "evidencia": [[m.name, _number(m.value), m.unit] for m in candidate.evidence],
    }
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ReviewerRoster:
    """Revisoras activas (`curated/candidatos/revisoras.json`, #237). Vacía = transición.

    Solo fija el régimen: con dos o más, la doble revisión es obligatoria. Una revisión
    de alguien que no está en la lista se acepta igual. `effective_from` es informativa:
    el régimen rige desde que se fusiona el fichero (el dominio no lee el reloj)."""

    reviewers: tuple[str, ...] = ()  # usuarios de GitHub, en el orden del fichero
    effective_from: date | None = None  # vigente_desde

    def __post_init__(self) -> None:
        if not isinstance(self.reviewers, tuple):
            raise InvalidCandidateReviewError("revisoras: debe ser una lista de usuarios")
        seen: set[str] = set()
        for position, user in enumerate(self.reviewers, start=1):
            if not is_github_user(user):
                raise InvalidCandidateReviewError(
                    f"revisoras: la revisora {position} no es un usuario de GitHub válido"
                )
            key = github_user_key(user)
            if key in seen:
                raise InvalidCandidateReviewError(
                    f"revisoras: la revisora {position} está repetida (sin distinguir mayúsculas)"
                )
            seen.add(key)
        if self.effective_from is not None and (
            not isinstance(self.effective_from, date) or isinstance(self.effective_from, datetime)
        ):
            raise InvalidCandidateReviewError("revisoras: vigente_desde debe ser una fecha")

    def double_required(self) -> bool:
        return len(self.reviewers) >= 2


TRANSITION = ReviewerRoster()
"""Política de transición: vale una sola revisión («revisión simple»)."""


@dataclass(frozen=True)
class CandidateReviewSet:
    """Lo que devuelve el port: las revisiones de un municipio y la política vigente."""

    reviews: tuple[CandidateReview, ...] = ()
    roster: ReviewerRoster = TRANSITION


@dataclass(frozen=True)
class ReviewedCandidate:
    candidate: CutCandidate
    fingerprint: str  # la huella actual: la que se copia en candidate_sha256 al aprobar
    status: EffectiveStatus
    reviews: tuple[CandidateReview, ...]  # todas las del candidato, incluidas las propuestas
    used: tuple[CandidateReview, ...]  # las que fijan el estado (tabla de #237)
    mode: ReviewMode | None  # solo con approved/rejected; None en el resto

    def stale_approvals(self) -> tuple[CandidateReview, ...]:
        """Aprobaciones de `used` cuya `candidate_sha256` no es la huella actual."""
        return tuple(
            r
            for r in self.used
            if r.status == "approved" and r.candidate_sha256 != self.fingerprint
        )


@dataclass(frozen=True)
class CandidateReviewState:
    municipality_code: str
    candidates: tuple[ReviewedCandidate, ...]  # por candidate_id
    orphans: tuple[CandidateReview, ...]  # revisiones sin candidato, por candidate_id y revisora
    roster: ReviewerRoster = TRANSITION

    def stale_ids(self) -> tuple[str, ...]:
        return tuple(c.candidate.candidate_id for c in self.candidates if c.status == "stale")

    def disputed_ids(self) -> tuple[str, ...]:
        return tuple(c.candidate.candidate_id for c in self.candidates if c.status == "en_disputa")

    def is_current(self) -> bool:
        """Sin aprobaciones caducadas ni revisiones huérfanas (`en_disputa` no caduca)."""
        return not self.stale_ids() and not self.orphans

    def approved(self) -> tuple[CutCandidate, ...]:
        """Los candidatos con una aprobación vigente (lo que podrá publicar #170)."""
        return tuple(c.candidate for c in self.candidates if c.status == "approved")


class StaleCandidateApprovalError(Exception):
    """Hay aprobaciones caducadas (cambió la huella) o revisiones huérfanas (el
    candidato ya no existe): análogo a `StaleApprovalError` (ADR 0043)."""

    def __init__(self, stale_ids: Sequence[str], orphan_ids: Sequence[str]) -> None:
        super().__init__(
            "Revisiones de candidatos no vigentes; caducadas: "
            + (", ".join(stale_ids) or "ninguna")
            + "; huérfanas: "
            + (", ".join(orphan_ids) or "ninguna")
        )
        self.stale_ids = tuple(stale_ids)
        self.orphan_ids = tuple(orphan_ids)


_Resolution = tuple[EffectiveStatus, tuple[CandidateReview, ...], ReviewMode | None]


def _reviewer_key(review: CandidateReview) -> str:
    return github_user_key(review.reviewed_by or "")


def _decision_order(review: CandidateReview) -> tuple[datetime, str]:
    assert review.reviewed_at is not None  # garantizado en una revisión no propuesta
    return (review.reviewed_at, _reviewer_key(review))


def _is_dispute(first: CandidateReview, second: CandidateReview) -> bool:
    return {first.status, second.status} == {"approved", "rejected"}


def _resolve(
    candidate_id: str,
    reviews: Sequence[CandidateReview],
    fingerprint: str,
    roster: ReviewerRoster,
) -> _Resolution:
    """Tabla de resolución del diseño de #237 (§1). Las revisiones `proposed`
    heredadas no deciden nada; las decisivas se ordenan por `reviewed_at` y revisora."""
    decisive = tuple(sorted((r for r in reviews if r.status != "proposed"), key=_decision_order))

    def current(review: CandidateReview) -> bool:
        return review.candidate_sha256 == fingerprint

    if not decisive:
        return "proposed", (), None
    if len(decisive) == 1:
        (only,) = decisive
        if only.status == "approved" and not current(only):
            return "stale", decisive, None
        if roster.double_required():
            return "proposed", decisive, None  # pendiente de segunda revisión
        return ("approved" if only.status == "approved" else "rejected"), decisive, "simple"
    if len(decisive) == 2:
        first, second = decisive
        if _is_dispute(first, second):
            return "en_disputa", decisive, None  # no caduca: no publica nada
        if first.status == "rejected":
            return "rejected", decisive, "doble"  # un rechazo no caduca
        if current(first) and current(second):
            return "approved", decisive, "doble"
        return "stale", decisive, None
    if len(decisive) == 3:
        first, second, third = decisive
        assert second.reviewed_at is not None and third.reviewed_at is not None
        if not _is_dispute(first, second):
            raise InvalidCandidateReviewError(
                f"{candidate_id}: tercera revisión sin disputa previa"
            )
        if not third.reviewed_at > second.reviewed_at:
            raise InvalidCandidateReviewError(
                f"{candidate_id}: la revisión de desempate debe ser posterior a las dos en disputa"
            )
        if _reviewer_key(third) not in CANDIDATE_TIEBREAKERS:
            raise InvalidCandidateReviewError(
                f"{candidate_id}: la revisión de desempate es de alguien fuera de la lista "
                "de desempate"
            )
        if third.review_note is None:
            raise InvalidCandidateReviewError(
                f"{candidate_id}: la revisión de desempate necesita review_note"
            )
        if third.status == "rejected":
            return "rejected", decisive, "desempate"
        if current(third):
            return "approved", decisive, "desempate"
        return "stale", decisive, None
    raise InvalidCandidateReviewError(f"{candidate_id}: más de tres revisiones")


def _group(reviews: Sequence[CandidateReview]) -> dict[str, list[CandidateReview]]:
    """Agrupa por `candidate_id` con las validaciones de conjunto: una sola revisión
    heredada por candidato y una sola revisión por persona y candidato."""
    by_id: dict[str, list[CandidateReview]] = {}
    for review in reviews:
        group = by_id.setdefault(review.candidate_id, [])
        if review.origin == "heredada" and any(r.origin == "heredada" for r in group):
            raise InvalidCandidateReviewError(f"{review.candidate_id}: candidate_id repetido")
        if review.reviewed_by is not None and any(
            r.reviewed_by is not None and _reviewer_key(r) == _reviewer_key(review) for r in group
        ):
            raise InvalidCandidateReviewError(
                f"{review.candidate_id}: reviewed_by repetido para el mismo candidato"
            )
        group.append(review)
    return by_id


def reconcile(
    report: MunicipalCutCandidateReport,
    reviews: CandidateReviewSet | Sequence[CandidateReview],
) -> CandidateReviewState:
    """Cruza los candidatos de un municipio con sus revisiones y resuelve el estado de
    cada uno (tabla de #237). Una secuencia suelta equivale a
    `CandidateReviewSet(tuple(reviews), TRANSITION)`: así las llamadas de #168, #170 y
    #172 siguen igual. Una revisión repetida o un desempate mal formado lanzan
    `InvalidCandidateReviewError` (mensaje por `candidate_id`, sin valores)."""
    review_set = (
        reviews if isinstance(reviews, CandidateReviewSet) else CandidateReviewSet(tuple(reviews))
    )
    by_id = _group(review_set.reviews)
    reviewed: list[ReviewedCandidate] = []
    for candidate in sorted(report.candidates, key=lambda c: c.candidate_id):
        fingerprint = candidate_fingerprint(candidate)
        found = tuple(by_id.get(candidate.candidate_id, ()))
        status, used, mode = _resolve(candidate.candidate_id, found, fingerprint, review_set.roster)
        reviewed.append(ReviewedCandidate(candidate, fingerprint, status, found, used, mode))
    present = {c.candidate_id for c in report.candidates}
    orphans = tuple(
        sorted(
            (r for r in review_set.reviews if r.candidate_id not in present),
            key=lambda r: (r.candidate_id, _reviewer_key(r)),
        )
    )
    return CandidateReviewState(
        report.municipality_code, tuple(reviewed), orphans, review_set.roster
    )


def check_candidate_approvals_current(state: CandidateReviewState) -> None:
    """Lanza `StaleCandidateApprovalError` si hay caducadas o huérfanas (lo usará #170
    antes de publicar; el listado solo informa)."""
    if not state.is_current():
        raise StaleCandidateApprovalError(
            state.stale_ids(), [r.candidate_id for r in state.orphans]
        )

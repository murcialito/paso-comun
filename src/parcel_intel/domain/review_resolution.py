"""Tabla de resolución común de la revisión humana — historia #534 (ADR de #534), que
extrae la de #237 (ADR 0068) sin cambiar su lógica.

La usan la revisión de candidatos a corte y la de indicios de franja: dos revisoras
independientes, desempate y transición. Cada revisión decisiva (aprobada o rechazada)
lleva una huella (`approved_sha256`) que una aprobación vigente debe igualar.

Los motivos de `ReviewResolutionError` no llevan id ni valores: quien llama les antepone
el id del elemento (que ya es público y validado). Solo stdlib.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Literal, Protocol

from parcel_intel.domain.historic_trail import ReviewStatus
from parcel_intel.domain.human_review import github_user_key

EffectiveStatus = Literal["proposed", "approved", "rejected", "stale", "en_disputa"]
ReviewMode = Literal["simple", "doble", "desempate"]

REVIEW_TIEBREAKERS: frozenset[str] = frozenset({"murcialito"})
"""Desempatadores (ADR de #237, §Desempate), como claves de `github_user_key`."""


class ReviewResolutionError(ValueError):
    """Un conjunto de revisiones de un elemento no se puede resolver. El motivo no lleva
    el id del elemento ni valores."""


class HumanDecision(Protocol):
    """Lo que la tabla necesita de una revisión."""

    @property
    def status(self) -> ReviewStatus: ...

    @property
    def reviewed_by(self) -> str | None: ...

    @property
    def reviewed_at(self) -> datetime | None: ...

    @property
    def review_note(self) -> str | None: ...

    @property
    def approved_sha256(self) -> str | None: ...


class DoubleReviewRegime(Protocol):
    """El régimen de revisoras (`ReviewerRoster`)."""

    def double_required(self) -> bool: ...


def reviewer_key(review: HumanDecision) -> str:
    return github_user_key(review.reviewed_by or "")


def _decision_order(review: HumanDecision) -> tuple[datetime, str]:
    assert review.reviewed_at is not None  # garantizado en una revisión no propuesta
    return (review.reviewed_at, reviewer_key(review))


def _is_dispute(first: HumanDecision, second: HumanDecision) -> bool:
    return {first.status, second.status} == {"approved", "rejected"}


def resolve_reviews[R: HumanDecision](
    reviews: Sequence[R], fingerprint: str, roster: DoubleReviewRegime
) -> tuple[EffectiveStatus, tuple[R, ...], ReviewMode | None]:
    """Tabla de resolución del diseño de #237 (§1). Las revisiones `proposed`
    heredadas no deciden nada; las decisivas se ordenan por `reviewed_at` y revisora."""
    decisive = tuple(sorted((r for r in reviews if r.status != "proposed"), key=_decision_order))

    def current(review: R) -> bool:
        return review.approved_sha256 == fingerprint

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
            raise ReviewResolutionError("tercera revisión sin disputa previa")
        if not third.reviewed_at > second.reviewed_at:
            raise ReviewResolutionError(
                "la revisión de desempate debe ser posterior a las dos en disputa"
            )
        if reviewer_key(third) not in REVIEW_TIEBREAKERS:
            raise ReviewResolutionError(
                "la revisión de desempate es de alguien fuera de la lista de desempate"
            )
        if third.review_note is None:
            raise ReviewResolutionError("la revisión de desempate necesita review_note")
        if third.status == "rejected":
            return "rejected", decisive, "desempate"
        if current(third):
            return "approved", decisive, "desempate"
        return "stale", decisive, None
    raise ReviewResolutionError("más de tres revisiones")

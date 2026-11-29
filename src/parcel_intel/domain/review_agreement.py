"""Concordancia entre revisoras de candidatos a corte — historia #242, ADR 0068.

Función pura sobre el estado de revisión (#237): un candidato aporta un par si tiene al
menos dos revisiones decisivas de dos personas distintas; el par son las dos primeras de
`used` (por `reviewed_at`). El desempate y las propuestas no cuentan; las aprobaciones
caducadas sí (se miden decisiones, no vigencia); las huérfanas no (no están en
`state.candidates`). No es publicable. Solo stdlib.
"""

from dataclasses import dataclass

from parcel_intel.domain.candidate_review import CandidateReviewState
from parcel_intel.domain.human_review import github_user_key

KAPPA_DECIMALS = 3
NO_PAIRS = "sin pares"
NO_VARIATION = "sin variación"


@dataclass(frozen=True)
class ReviewPair:
    """Decisiones de dos revisoras sobre un candidato. `first` y `second` son las claves
    de revisora en orden alfabético y `*_approved` si cada una aprobó."""

    first: str
    second: str
    first_approved: bool
    second_approved: bool

    @property
    def agrees(self) -> bool:
        return self.first_approved == self.second_approved


@dataclass(frozen=True)
class PairAgreement:
    """Acuerdo de una pareja de revisoras (clave alfabética `first` < `second`)."""

    first: str
    second: str
    pairs: int
    agreements: int
    first_approved: int
    first_rejected: int
    second_approved: int
    second_rejected: int
    kappa: float | None  # None si no es calculable
    kappa_reason: str | None  # motivo si `kappa` es None


@dataclass(frozen=True)
class MunicipalAgreement:
    municipality_code: str
    pairs: int
    agreements: int
    by_pair: tuple[PairAgreement, ...]

    @property
    def percent(self) -> float | None:
        """Acuerdo bruto en % (K/N); None sin pares."""
        if self.pairs == 0:
            return None
        return self.agreements / self.pairs * 100


def cohen_kappa(
    pairs: int, agreements: int, first_approved: int, second_approved: int
) -> tuple[float | None, str | None]:
    """κ de Cohen con las categorías {aprobado, rechazado}. Devuelve `(valor, None)`
    redondeado a 3 decimales o `(None, motivo)` sin pares o con pe = 1."""
    if pairs <= 0:
        return None, NO_PAIRS
    observed = agreements / pairs
    pa = first_approved / pairs
    pb = second_approved / pairs
    expected = pa * pb + (1 - pa) * (1 - pb)
    if expected >= 1:
        return None, NO_VARIATION
    return round((observed - expected) / (1 - expected), KAPPA_DECIMALS) + 0.0, None


def review_pairs(state: CandidateReviewState) -> tuple[ReviewPair, ...]:
    result: list[ReviewPair] = []
    for item in state.candidates:
        if len(item.used) < 2:
            continue
        one, two = item.used[0], item.used[1]
        key_one = github_user_key(one.reviewed_by or "")
        key_two = github_user_key(two.reviewed_by or "")
        if key_one == key_two:
            continue
        if key_one > key_two:
            one, two, key_one, key_two = two, one, key_two, key_one
        result.append(
            ReviewPair(key_one, key_two, one.status == "approved", two.status == "approved")
        )
    return tuple(result)


def agreement(state: CandidateReviewState) -> MunicipalAgreement:
    pairs = review_pairs(state)
    groups: dict[tuple[str, str], list[ReviewPair]] = {}
    for pair in pairs:
        groups.setdefault((pair.first, pair.second), []).append(pair)
    by_pair: list[PairAgreement] = []
    for (first, second), members in sorted(groups.items()):
        total = len(members)
        agreed = sum(1 for m in members if m.agrees)
        first_yes = sum(1 for m in members if m.first_approved)
        second_yes = sum(1 for m in members if m.second_approved)
        kappa, reason = cohen_kappa(total, agreed, first_yes, second_yes)
        by_pair.append(
            PairAgreement(
                first,
                second,
                total,
                agreed,
                first_yes,
                total - first_yes,
                second_yes,
                total - second_yes,
                kappa,
                reason,
            )
        )
    return MunicipalAgreement(
        state.municipality_code,
        len(pairs),
        sum(1 for p in pairs if p.agrees),
        tuple(by_pair),
    )

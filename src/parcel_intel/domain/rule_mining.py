"""Minado determinista de reglas candidatas a partir de las decisiones de revisión de indicios —
historia #1048, ADR de #1041 (método `candidatas_reglas@1`).

Sin LLM, sin red, sin reloj. La unidad es el **tramo decidido** (`approved` o `rejected`), no la
decisión: una doble revisión no pesa el doble. Una condición es una o dos parejas (señal, valor)
del catálogo cerrado `senales_revision@1`; por condición se cuentan los casos del objetivo que
cubre (soporte), los del resto y la precisión. Una candidata solo es una pregunta con datos:
para usarse pasa por su historia, su medición y la aprobación humana (ADR 0019).

Solo stdlib.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Final, Literal

from parcel_intel.domain.indicio_review import (
    INDICIO_QUALIFIERS,
    IndicioReview,
    IndicioReviewSet,
    IndicioReviewState,
    transferred_indicio_reviews,
)
from parcel_intel.domain.review_resolution import EffectiveStatus
from parcel_intel.domain.review_signals import (
    SIGNAL_CATALOGUE,
    UNUSABLE_VALUES,
    describe_condition,
    feature_signals,
)

MINING_METHOD: Final = "candidatas_reglas@1"
"""Sube con cualquier cambio de la regla de minado, del catálogo de señales o de un umbral por
defecto."""
DEFAULT_MIN_SUPPORT: Final = 5
DEFAULT_MIN_PRECISION: Final = Fraction(3, 4)
DEFAULT_MAXIMUM: Final = 20
NEAR_MISSES: Final = 5
"""Valores iniciales NO validados (`umbral_validado: false`), a revisar con el fundador."""

TARGET_REJECTED: Final = "rechazado"
QUALIFIER_TARGET_PREFIX: Final = "calificativo:"

Condition = tuple[tuple[str, str], ...]
ConditionClass = Literal[
    "propuesta",
    "descartada_por_soporte",
    "descartada_por_precision",
    "descartada_por_redundancia",
]

NOT_ENOUGH_CASES: Final = "pocos_casos"
NONE_PASSES: Final = "ninguna_supera_umbrales"
ACCOUNTING_FAILED: Final = "las clases de revisiones no suman las leídas; no se informa a medias"
INVALID_THRESHOLD: Final = "umbral de minado no válido"


class RuleMiningError(ValueError):
    """El minado no puede dar un informe fiable. El texto es fijo: nunca lleva ids ni valores."""


# --- 1. Recuento de decisiones ------------------------------------------------------------


@dataclass(frozen=True)
class ReviewAccounting:
    """Cada revisión leída cae en exactamente una clase. `read` es la suma de las clases."""

    read: int = 0
    united: int = 0  # decide el estado de un tramo aprobado o rechazado
    united_by_transfer: int = 0  # la original de un traslado (ADR 0148)
    united_inherited: int = 0  # rechazo de un origen absorbido por un tramo unido (ADR 0133 §6)
    stale: int = 0  # en un tramo con la aprobación caducada
    in_dispute: int = 0
    not_decisive: int = 0  # en un tramo, pero no fija su estado
    orphan_previous_id: int = 0
    orphan_replaced_stretch: int = 0
    orphan_retired_indicio: int = 0

    def classes(self) -> Mapping[str, int]:
        """Las clases con su nombre del informe, en orden fijo (sin `leidas`)."""
        return {
            "unida": self.united,
            "unida_por_traslado": self.united_by_transfer,
            "unida_heredada": self.united_inherited,
            "caducada": self.stale,
            "en_disputa": self.in_dispute,
            "no_decisiva": self.not_decisive,
            "huerfana_id_anterior": self.orphan_previous_id,
            "huerfana_tramo_sustituido": self.orphan_replaced_stretch,
            "huerfana_indicio_retirado": self.orphan_retired_indicio,
        }

    @property
    def total(self) -> int:
        return sum(self.classes().values())

    def __add__(self, other: "ReviewAccounting") -> "ReviewAccounting":
        return ReviewAccounting(
            read=self.read + other.read,
            united=self.united + other.united,
            united_by_transfer=self.united_by_transfer + other.united_by_transfer,
            united_inherited=self.united_inherited + other.united_inherited,
            stale=self.stale + other.stale,
            in_dispute=self.in_dispute + other.in_dispute,
            not_decisive=self.not_decisive + other.not_decisive,
            orphan_previous_id=self.orphan_previous_id + other.orphan_previous_id,
            orphan_replaced_stretch=self.orphan_replaced_stretch + other.orphan_replaced_stretch,
            orphan_retired_indicio=self.orphan_retired_indicio + other.orphan_retired_indicio,
        )


def account_reviews(state: IndicioReviewState, reviews: IndicioReviewSet) -> ReviewAccounting:
    """Clasifica cada revisión de `reviews` en una sola clase. Las revisiones se comparan por
    valor (son datos congelados), no por identidad: `reviews` puede ser una segunda lectura de
    los mismos ficheros. Orden: heredada, por traslado, huérfana, unida (en `used` de un tramo
    decidido), caducada, en disputa y no decisiva. Si las clases no suman las leídas,
    `RuleMiningError`."""
    inherited = {r for item in state.indicios for r in item.inherited}
    carried = {
        original for pairs in transferred_indicio_reviews(reviews).values() for _, original in pairs
    }
    orphans = {o.review: o.reason for o in state.orphans}
    by_status: dict[IndicioReview, EffectiveStatus] = {}
    used: set[IndicioReview] = set()
    for item in state.indicios:
        used.update(item.used)
        for review in item.reviews:
            by_status.setdefault(review, item.status)
    counts = dict.fromkeys(ReviewAccounting().classes(), 0)
    for review in reviews.reviews:
        if review in inherited:
            counts["unida_heredada"] += 1
        elif review in carried:
            counts["unida_por_traslado"] += 1
        elif review in orphans:
            counts[f"huerfana_{orphans[review]}"] += 1
        elif by_status.get(review) in ("approved", "rejected") and review in used:
            counts["unida"] += 1
        elif by_status.get(review) == "stale":
            counts["caducada"] += 1
        elif by_status.get(review) == "en_disputa":
            counts["en_disputa"] += 1
        else:
            counts["no_decisiva"] += 1
    accounting = ReviewAccounting(
        read=len(reviews.reviews),
        united=counts["unida"],
        united_by_transfer=counts["unida_por_traslado"],
        united_inherited=counts["unida_heredada"],
        stale=counts["caducada"],
        in_dispute=counts["en_disputa"],
        not_decisive=counts["no_decisiva"],
        orphan_previous_id=counts["huerfana_id_anterior"],
        orphan_replaced_stretch=counts["huerfana_tramo_sustituido"],
        orphan_retired_indicio=counts["huerfana_indicio_retirado"],
    )
    if accounting.total != accounting.read:
        raise RuleMiningError(ACCOUNTING_FAILED)
    return accounting


# --- 2. Ejemplos --------------------------------------------------------------------------


@dataclass(frozen=True)
class StretchRecord:
    """Un tramo de una entrada: sus señales, su estado resuelto y los calificativos vigentes."""

    signals: Mapping[str, str]
    status: EffectiveStatus
    qualifiers: tuple[str, ...] = ()

    @property
    def decided(self) -> bool:
        return self.status in ("approved", "rejected")


def stretch_records(state: IndicioReviewState) -> tuple[StretchRecord, ...]:
    """Todos los tramos del municipio, en el orden publicado."""
    return tuple(
        StretchRecord(feature_signals(item.item), item.status, item.qualifiers)
        for item in state.indicios
    )


def target_names() -> tuple[str, ...]:
    """`rechazado` y un objetivo por calificativo de la lista cerrada."""
    return (TARGET_REJECTED, *(f"{QUALIFIER_TARGET_PREFIX}{q}" for q in INDICIO_QUALIFIERS))


def is_target_case(target: str, record: StretchRecord) -> bool:
    """El tramo es un caso del objetivo (solo tiene sentido en un tramo decidido)."""
    if target == TARGET_REJECTED:
        return record.status == "rejected"
    return record.status == "approved" and target.removeprefix(QUALIFIER_TARGET_PREFIX) in (
        record.qualifiers
    )


# --- 3. Minado ----------------------------------------------------------------------------


@dataclass(frozen=True)
class MiningThresholds:
    min_support: int = DEFAULT_MIN_SUPPORT
    min_precision: Fraction = DEFAULT_MIN_PRECISION
    maximum: int = DEFAULT_MAXIMUM

    def __post_init__(self) -> None:
        if self.min_support < 1 or self.maximum < 1 or not 0 < self.min_precision <= 1:
            raise RuleMiningError(INVALID_THRESHOLD)


@dataclass(frozen=True)
class ConditionStats:
    condition: Condition
    covers_target: int
    covers_rest: int

    @property
    def support(self) -> int:
        return self.covers_target

    @property
    def precision(self) -> Fraction:
        return Fraction(self.covers_target, self.covers_target + self.covers_rest)

    @property
    def description(self) -> str:
        return describe_condition(self.condition)


@dataclass(frozen=True)
class TargetResult:
    target: str
    cases: int
    rest: int
    evaluated: int
    discarded_support: int
    discarded_precision: int
    discarded_redundancy: int
    proposed: tuple[ConditionStats, ...]  # ya con el tope aplicado
    truncated: int
    near_misses: tuple[ConditionStats, ...]
    empty_reason: str | None
    classes: Mapping[Condition, ConditionClass]
    stats: Mapping[Condition, ConditionStats]

    @property
    def base_rate(self) -> Fraction | None:
        return Fraction(self.cases, self.cases + self.rest) if self.cases + self.rest else None


def _rank(stats: ConditionStats) -> tuple[Fraction, int, str]:
    return (-stats.precision, -stats.support, stats.description)


def mine_target(
    target: str, records: Sequence[StretchRecord], thresholds: MiningThresholds
) -> TargetResult:
    """Todas las condiciones de 1 o 2 señales que cubren algún tramo decidido, cada una en una
    sola clase y en este orden: soporte, precisión, redundancia, propuesta."""
    decided = [r for r in records if r.decided]
    positive = 0
    masks: dict[tuple[str, str], int] = {}
    order: dict[tuple[str, str], tuple[int, int]] = {}
    for index, record in enumerate(decided):
        if is_target_case(target, record):
            positive |= 1 << index
    for s_index, spec in enumerate(SIGNAL_CATALOGUE):
        for v_index, value in enumerate(spec.values):
            if value in UNUSABLE_VALUES:
                continue
            mask = 0
            for index, record in enumerate(decided):
                if record.signals.get(spec.name) == value:
                    mask |= 1 << index
            if mask:
                masks[(spec.name, value)] = mask
                order[(spec.name, value)] = (s_index, v_index)
    cases = positive.bit_count()
    keys = sorted(masks, key=lambda key: order[key])
    coverage: dict[Condition, int] = {(key,): masks[key] for key in keys}
    for position, first in enumerate(keys):
        for second in keys[position + 1 :]:
            if first[0] == second[0]:
                continue
            both = masks[first] & masks[second]
            if both:
                coverage[(first, second)] = both

    def stats_of(condition: Condition, mask: int) -> ConditionStats:
        hit = (mask & positive).bit_count()
        return ConditionStats(condition, hit, mask.bit_count() - hit)

    stats = {condition: stats_of(condition, mask) for condition, mask in coverage.items()}
    classes: dict[Condition, ConditionClass] = {}
    survivors: list[Condition] = []
    for condition, item in stats.items():
        if item.support < thresholds.min_support:
            classes[condition] = "descartada_por_soporte"
        elif item.precision < thresholds.min_precision:
            classes[condition] = "descartada_por_precision"
        elif len(condition) == 2 and _redundant_pair(condition, coverage, stats):
            classes[condition] = "descartada_por_redundancia"
        else:
            survivors.append(condition)
    best: dict[int, Condition] = {}
    for condition in survivors:
        mask = coverage[condition]
        kept = best.get(mask)
        if kept is None or _tie_key(condition, order) < _tie_key(kept, order):
            best[mask] = condition
    for condition in survivors:
        classes[condition] = (
            "propuesta" if best[coverage[condition]] == condition else "descartada_por_redundancia"
        )
    proposed_all = sorted((stats[c] for c, cls in classes.items() if cls == "propuesta"), key=_rank)
    near = sorted(
        (stats[c] for c, cls in classes.items() if cls == "descartada_por_precision"), key=_rank
    )
    proposed = tuple(proposed_all[: thresholds.maximum])
    if cases < thresholds.min_support:
        reason: str | None = NOT_ENOUGH_CASES
    elif not proposed_all:
        reason = NONE_PASSES
    else:
        reason = None
    counted = list(classes.values())
    return TargetResult(
        target=target,
        cases=cases,
        rest=len(decided) - cases,
        evaluated=len(classes),
        discarded_support=counted.count("descartada_por_soporte"),
        discarded_precision=counted.count("descartada_por_precision"),
        discarded_redundancy=counted.count("descartada_por_redundancia"),
        proposed=proposed,
        truncated=len(proposed_all) - len(proposed),
        near_misses=tuple(near[:NEAR_MISSES]),
        empty_reason=reason,
        classes=classes,
        stats=stats,
    )


def _tie_key(
    condition: Condition, order: Mapping[tuple[str, str], tuple[int, int]]
) -> tuple[int, tuple[tuple[int, int], ...]]:
    """Con la misma cobertura exacta se queda la de menos señales y luego la primera en el
    orden del catálogo."""
    return (len(condition), tuple(order[key] for key in condition))


def _redundant_pair(
    condition: Condition,
    coverage: Mapping[Condition, int],
    stats: Mapping[Condition, ConditionStats],
) -> bool:
    """Una conjunción cuya cobertura es la de una de sus partes, o cuya precisión no supera
    estrictamente la de las dos."""
    first, second = (condition[0],), (condition[1],)
    mask = coverage[condition]
    if mask in (coverage[first], coverage[second]):
        return True
    return stats[condition].precision <= max(stats[first].precision, stats[second].precision)


# --- 4. Impacto ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Impact:
    """Qué pasaría con los tramos de una entrada si la candidata estuviera activa. Solo es
    una medición: nada se cambia."""

    would_change: int
    matching_rejections: int
    lost_approvals: int
    pending_affected: int


def covers(condition: Condition, record: StretchRecord) -> bool:
    return all(record.signals.get(name) == value for name, value in condition)


def impact_of(condition: Condition, target: str, records: Sequence[StretchRecord]) -> Impact:
    covered = [r for r in records if covers(condition, r)]
    return Impact(
        would_change=sum(1 for r in covered if r.decided and not is_target_case(target, r))
        + sum(1 for r in covered if not r.decided),
        matching_rejections=sum(1 for r in covered if r.status == "rejected"),
        lost_approvals=sum(1 for r in covered if r.status == "approved"),
        pending_affected=sum(1 for r in covered if not r.decided),
    )


# --- 5. Reglas ya activas -----------------------------------------------------------------


@dataclass(frozen=True)
class ActiveRule:
    """Una regla determinista ya activa, como condición sobre el catálogo de señales."""

    method: str
    story: int
    condition: Condition
    removes: bool  # retira tramos: sus decisiones quedan huérfanas en la publicación de hoy


ACTIVE_RULES: Final[tuple[ActiveRule, ...]] = (
    ActiveRule("cruce_cauce@1", 1006, (("cruce_cauce", "cruce_cauce"),), removes=False),
)
"""#1017–#1020 y #1039 aún no están activas: cada una, al fusionarse, añade aquí su entrada y,
si su señal no está en el catálogo, la señal (ADR de #1041 §5)."""

RuleResult = Literal[
    "salio_como_candidata",
    "descartada_por_soporte",
    "descartada_por_precision",
    "descartada_por_redundancia",
    "no_medible",
]


@dataclass(frozen=True)
class RuleEvaluation:
    rule: ActiveRule
    entry: str
    result: RuleResult
    reason: str | None = None  # `sin_senal` o `sin_publicacion_previa` con `no_medible`
    covers_target: int | None = None
    covers_rest: int | None = None


def evaluate_active_rule(
    rule: ActiveRule,
    entry: str,
    records: Sequence[StretchRecord],
    rejected: TargetResult,
    previous_to: Sequence[str] = (),
) -> RuleEvaluation:
    """Dónde cae la regla en el minado de `rechazado` de una entrada, o por qué no se puede
    medir. Una regla del catálogo nunca se omite."""
    if rule.removes and rule.method not in previous_to:
        return RuleEvaluation(rule, entry, "no_medible", "sin_publicacion_previa")
    names = {name for name, _ in rule.condition}
    if not any(
        r.decided and all(r.signals.get(n, "sin_datos") not in UNUSABLE_VALUES for n in names)
        for r in records
    ):
        return RuleEvaluation(rule, entry, "no_medible", "sin_senal")
    item = rejected.stats.get(rule.condition)
    cls = rejected.classes.get(rule.condition)
    if item is None or cls is None:
        return RuleEvaluation(rule, entry, "descartada_por_soporte", None, 0, 0)
    result: RuleResult = "salio_como_candidata" if cls == "propuesta" else cls
    return RuleEvaluation(rule, entry, result, None, item.covers_target, item.covers_rest)

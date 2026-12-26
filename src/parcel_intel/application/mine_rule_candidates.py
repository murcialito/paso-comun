"""Reglas candidatas a partir de las decisiones de revisión de indicios — historia #1048, ADR de
#1041.

Por entrada (hoy una sola, `actual`): lista cada municipio con `ListIndicioReviewsUseCase`
(la unión por huella y por `tramo` es la de `reconcile_indicios`, sin reimplementarla), cuenta
cada revisión leída en una sola clase, saca las señales de cada tramo, mina las condiciones de
cada objetivo, mide el impacto de cada candidata y escribe el informe interno. No usa red, LLM ni
reloj, y no escribe nada fuera del informe. Un municipio que falla hace fallar el comando entero:
no se mina con datos a medias.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from parcel_intel.application.list_indicio_reviews import ListIndicioReviewsUseCase
from parcel_intel.domain.infrastructure_crossing import publication_fingerprint
from parcel_intel.domain.rule_candidate_report import (
    EntryReport,
    render_report,
    reviews_fingerprint,
    rule_candidate_report_document,
)
from parcel_intel.domain.rule_mining import (
    ACTIVE_RULES,
    TARGET_REJECTED,
    MiningThresholds,
    ReviewAccounting,
    RuleEvaluation,
    RuleMiningError,
    StretchRecord,
    TargetResult,
    account_reviews,
    evaluate_active_rule,
    mine_target,
    stretch_records,
    target_names,
)
from parcel_intel.ports.indicio_review_source import IndicioReviewSource
from parcel_intel.ports.rule_candidate_report_sink import RuleCandidateReportSink

NO_ENTRIES = "no hay ninguna entrada que minar"


@dataclass(frozen=True)
class MiningBatch:
    """Una entrada del minado: los municipios, cómo listar sus revisiones y de dónde leerlas."""

    name: str
    municipalities: tuple[str, ...]
    listing: ListIndicioReviewsUseCase
    reviews: IndicioReviewSource
    previous_to: tuple[str, ...] = ()  # métodos de regla a los que esta publicación es previa


@dataclass(frozen=True)
class ObjectiveSummary:
    target: str
    cases: int
    rest: int
    proposed: int
    empty_reason: str | None


@dataclass(frozen=True)
class MiningSummary:
    """Lo que ve la CLI: recuentos, sin ids ni rutas."""

    accounting: tuple[tuple[str, ReviewAccounting], ...]
    objectives: tuple[ObjectiveSummary, ...]
    rules: tuple[RuleEvaluation, ...]


class MineRuleCandidatesUseCase:
    """Con una sola entrada: la unión de entradas sin duplicar tramos es de la historia #1049."""

    def __init__(self, batches: Sequence[MiningBatch], sink: RuleCandidateReportSink) -> None:
        self._batches = tuple(batches)
        self._sink = sink

    def execute(self, thresholds: MiningThresholds | None = None) -> MiningSummary:
        limits = thresholds or MiningThresholds()
        if not self._batches:
            raise RuleMiningError(NO_ENTRIES)
        entries = tuple(self._entry(batch) for batch in self._batches)
        records = tuple(r for entry in entries for r in entry.records)
        results = tuple(mine_target(name, records, limits) for name in target_names())
        rejected = results[0]
        assert rejected.target == TARGET_REJECTED
        evaluations = tuple(
            evaluate_active_rule(rule, entry.name, entry.records, rejected, batch.previous_to)
            for rule in ACTIVE_RULES
            for entry, batch in zip(entries, self._batches, strict=True)
        )
        document = rule_candidate_report_document(entries, results, evaluations, limits)
        self._sink.write(render_report(document))
        return MiningSummary(
            accounting=tuple((entry.name, entry.accounting) for entry in entries),
            objectives=tuple(_summary(result) for result in results),
            rules=evaluations,
        )

    def _entry(self, batch: MiningBatch) -> EntryReport:
        accounting = ReviewAccounting()
        records: list[StretchRecord] = []
        publication: dict[str, str] = {}
        review_sets = []
        for listing in batch.listing.execute(batch.municipalities):
            state = listing.state
            if listing.outcome == "fallo" or state is None:
                raise RuleMiningError(f"{listing.municipality_code}: {listing.error}")
            reviews = batch.reviews.reviews(listing.municipality_code)
            review_sets.append(reviews)
            accounting += account_reviews(state, reviews)
            records.extend(stretch_records(state))
            publication[listing.municipality_code] = publication_fingerprint(
                [item.item for item in state.indicios]
            )
        return EntryReport(
            name=batch.name,
            municipalities=tuple(batch.municipalities),
            publication_fingerprints=publication,
            reviews_fingerprint=reviews_fingerprint(review_sets),
            accounting=accounting,
            records=tuple(records),
        )


def _summary(result: TargetResult) -> ObjectiveSummary:
    return ObjectiveSummary(
        result.target,
        result.cases,
        result.rest,
        len(result.proposed) + result.truncated,
        result.empty_reason,
    )

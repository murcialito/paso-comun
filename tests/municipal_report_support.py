"""Dobles y datos sintéticos para el informe por destinatario (historia #570). Sin red."""

from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from typing import cast, get_args

from parcel_intel.application.build_convergence_tables import (
    MunicipalConvergence,
    StretchConvergence,
)
from parcel_intel.application.build_municipal_report import BuildMunicipalReportUseCase
from parcel_intel.domain.candidate_review import (
    CandidateReview,
    CandidateReviewSet,
    candidate_fingerprint,
)
from parcel_intel.domain.convergence import (
    APPEARS_MIN_FRACTION,
    CONVERGENCE_METHOD,
    CONVERGENCE_TITLE,
    CONVERGENCE_WARNING,
    LAYER_ROW_LABEL,
    ConvergenceRow,
    ConvergenceStretch,
    ConvergenceTable,
    YearSpan,
)
from parcel_intel.domain.cut_candidate import CutCandidate, MunicipalCutCandidateReport
from parcel_intel.domain.discrepancy_criterion import CRITERION
from parcel_intel.domain.legal_status import TrailLegalState
from parcel_intel.domain.network_priority import MunicipalNetworkPriorityReport
from parcel_intel.domain.public_card import SOURCE_POLICY
from parcel_intel.domain.published_legal_status import PublishedLegalStatus
from parcel_intel.domain.report_recipient import (
    Recipient,
    RecipientCatalog,
    RecipientProvenance,
)
from parcel_intel.domain.trail import SourceKind
from tests import priority_queue_support as ps
from tests.fixtures.candidatos_revision import generar

INE = generar.INE
WHEN = datetime(2026, 11, 28, tzinfo=UTC)
PROVENANCE = RecipientProvenance("https://example.org/sintetica", date(2099, 1, 1), "licencia")
CATASTRO_ID = "99999A00109101"


def entity(codes: Sequence[str] = (INE,)) -> Recipient:
    return Recipient(
        recipient_id="entidad-vias",
        kind="entidad",
        name="Entidad sintética",
        unit="Unidad sintética",
        parent_body="Órgano sintético",
        competences=("vias_pecuarias",),
        municipalities=tuple(sorted(codes)),
        provenance=PROVENANCE,
    )


def town(code: str = INE) -> Recipient:
    return Recipient(
        recipient_id=f"ayto-{code}",
        kind="ayuntamiento",
        name=f"Ayuntamiento de Sintético {code}",
        unit=None,
        parent_body=None,
        competences=("caminos_municipales",),
        municipalities=(code,),
        provenance=PROVENANCE,
    )


def catalog(*codes: str) -> RecipientCatalog:
    found = codes or (INE,)
    return RecipientCatalog(recipients=(*(town(c) for c in found), entity(found)))


def via_candidate() -> CutCandidate:
    return generar.candidates()["aprobado"]


def catastro_candidate() -> CutCandidate:
    """Sujeto de Catastro, sin vía pecuaria que lo corrobore: va al ayuntamiento."""
    return generar.make_candidate(
        "catastro_vt", CATASTRO_ID, (generar._line(0, 3000, 120),), 0.6, 0.4
    )


def approval(candidate: CutCandidate, by: str = "r") -> CandidateReview:
    return CandidateReview(
        candidate.candidate_id,
        "approved",
        reviewed_by=by,
        reviewed_at=WHEN,
        candidate_sha256=candidate_fingerprint(candidate),
    )


def candidates_report(*candidates: CutCandidate) -> MunicipalCutCandidateReport:
    base = generar.report()
    return MunicipalCutCandidateReport(
        municipality_code=base.municipality_code,
        method=base.method,
        discrepancy_criterion_id=base.discrepancy_criterion_id,
        base_record_ids=base.base_record_ids,
        signals=base.signals,
        candidates=tuple(sorted(candidates, key=lambda c: c.candidate_id)),
    )


def kind_of(key: str) -> SourceKind:
    assert key in get_args(SourceKind)
    return cast(SourceKind, key)


def table(
    candidate_id: str,
    code: str = INE,
    *,
    appears: Sequence[str] = (),
    historic: Mapping[str, str] | None = None,
) -> ConvergenceTable:
    rows = [
        ConvergenceRow(
            source_key=key,
            label=LAYER_ROW_LABEL[kind_of(key)],
            evidence_kind="trazado",
            value="aparece",
            years=YearSpan(2014, 2014),
            consulted_on=date(2026, 11, 26),
            links=(),
            attributions=(SOURCE_POLICY[kind_of(key)].attribution,),
        )
        for key in appears
    ]
    for key, value in (historic or {}).items():
        covered = value != "sin_cobertura"
        rows.append(
            ConvergenceRow(
                source_key=key,
                label=LAYER_ROW_LABEL[kind_of(key)],
                evidence_kind="trazado",
                value=value,  # type: ignore[arg-type]
                years=YearSpan(1875, 1875) if covered else None,
                consulted_on=date(2026, 11, 26) if covered else None,
                links=(),
                attributions=(SOURCE_POLICY[kind_of(key)].attribution,) if covered else (),
            )
        )
    return ConvergenceTable(
        stretch_id=candidate_id,
        municipality_code=code,
        title=CONVERGENCE_TITLE,
        rows=tuple(rows),
        warning=CONVERGENCE_WARNING,
        method=CONVERGENCE_METHOD,
        criterion=CRITERION,
        appears_min_fraction=APPEARS_MIN_FRACTION,
    )


class Candidates:
    def __init__(self, reports: Mapping[str, MunicipalCutCandidateReport | Exception]) -> None:
        self._reports = reports

    def get_report(self, municipality_code: str) -> MunicipalCutCandidateReport | None:
        found = self._reports.get(municipality_code)
        if isinstance(found, Exception):
            raise found
        return found


class Reviews:
    def __init__(self, reviews: Mapping[str, tuple[CandidateReview, ...] | Exception]) -> None:
        self._reviews = reviews

    def reviews(self, municipality_code: str) -> CandidateReviewSet:
        found = self._reviews.get(municipality_code, ())
        if isinstance(found, Exception):
            raise found
        return CandidateReviewSet(found)


class Priorities:
    def __init__(self, reports: Mapping[str, MunicipalNetworkPriorityReport | None]) -> None:
        self._reports = reports

    def get_report(self, municipality_code: str) -> MunicipalNetworkPriorityReport | None:
        return self._reports.get(municipality_code)


class Recipients:
    def __init__(self, found: RecipientCatalog | Exception) -> None:
        self._found = found
        self.calls = 0

    def catalog(self) -> RecipientCatalog:
        self.calls += 1
        if isinstance(self._found, Exception):
            raise self._found
        return self._found


class Convergence:
    """Tabla por tramo; `tables` por candidate_id (sin entrada = «sin tabla»)."""

    def __init__(self, tables: Mapping[str, ConvergenceTable | str]) -> None:
        self._tables = tables

    def __call__(
        self, municipality_code: str, stretches: Sequence[ConvergenceStretch]
    ) -> MunicipalConvergence:
        results = []
        for stretch in stretches:
            found = self._tables.get(stretch.stretch_id)
            if found is None:
                continue
            if isinstance(found, str):
                results.append(StretchConvergence(stretch.stretch_id, None, found))
            else:
                results.append(StretchConvergence(stretch.stretch_id, found, None))
        return MunicipalConvergence(municipality_code, tuple(results))


class LegalStatuses:
    def __init__(self, states: Mapping[str, TrailLegalState]) -> None:
        self._states = states
        self.requested: list[str] = []

    def __call__(
        self, municipality_code: str, indicios: Sequence[tuple[str, str, tuple[str, ...]]]
    ) -> dict[str, tuple[PublishedLegalStatus, ...]]:
        self.requested = [record_id for record_id, _, _ in indicios]
        return {
            record_id: (PublishedLegalStatus("Vía sintética", self._states[record_id], "t", ()),)
            for record_id, _, _ in indicios
            if record_id in self._states
        }


def priority_report(kinds: Mapping[str, str]) -> MunicipalNetworkPriorityReport:
    return ps.report(INE, dict(kinds))


def use_case(
    candidates: Mapping[str, MunicipalCutCandidateReport | Exception],
    reviews: Mapping[str, tuple[CandidateReview, ...] | Exception],
    tables: Mapping[str, ConvergenceTable | str],
    *,
    recipients: RecipientCatalog | Exception | None = None,
    priorities: Mapping[str, MunicipalNetworkPriorityReport | None] | None = None,
    legal: Mapping[str, TrailLegalState] | None = None,
) -> BuildMunicipalReportUseCase:
    return BuildMunicipalReportUseCase(
        Candidates(candidates),
        Reviews(reviews),
        Priorities(priorities or {}),
        Recipients(recipients if recipients is not None else catalog()),
        Convergence(tables),
        LegalStatuses(legal or {}),
    )

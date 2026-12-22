"""Caso de uso: informes por (destinatario, municipio) de los tramos aprobados (historia #570).

Por municipio: candidatos (#128) + revisiones humanas (#168, #237) → solo aprobados vigentes
→ tabla de convergencia de cada tramo (fuentes que lo corroboran y mapas antiguos) → área de
competencia y destinatario (#568) → estado jurídico de la vía pecuaria (#399) y prioridad de
red (#212, solo como orden) → un `Report` por destinatario. Con varios municipios, un
`ReportIndex` por destinatario. Sin red, sin LLM, sin reloj y sin escribir nada: el texto de
la carta, el render y el comando son de #569 y #571.

Un municipio sin aprobados vigentes sale `sin_tramos_aprobados` (no es fallo). Un fichero no
válido, una aprobación caducada, un destinatario sin resolver o una fuente que falta fallan
ese municipio (el lote sigue) con un motivo fijo, sin repetir valores rechazados. Los
colaboradores de otras historias entran como funciones (sus casos de uso existentes), sin
port ni adapter nuevos.
"""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal, get_args

from parcel_intel.application.build_convergence_tables import MunicipalConvergence
from parcel_intel.application.build_indicio_legal_statuses import IndicioLegalStatusError
from parcel_intel.application.list_candidate_reviews import (
    NO_PRIORITY_FILE,
    NOT_IN_PRIORITY_REPORT,
)
from parcel_intel.domain.candidate_review import (
    InvalidCandidateReviewError,
    ReviewedCandidate,
    is_provisional_review,
    reconcile,
)
from parcel_intel.domain.convergence import (
    ConvergenceNotComputableError,
    ConvergenceStretch,
    ConvergenceTable,
    stretch_from_candidate,
)
from parcel_intel.domain.legal_status import TRAIL_LEGAL_STATES, TrailLegalState
from parcel_intel.domain.municipal_report import (
    HISTORIC_SOURCES,
    HistoricMapEvidence,
    InvalidMunicipalReportError,
    Report,
    ReportIndex,
    ReportStretch,
    StretchEvidence,
    build_indexes,
    build_report,
)
from parcel_intel.domain.network_priority import NetworkPriority
from parcel_intel.domain.published_legal_status import PublishedLegalStatus
from parcel_intel.domain.report_recipient import (
    CompetenceResolutionError,
    InvalidRecipientError,
    RecipientAssignment,
    RecipientCatalog,
    assign_recipients,
    resolve_competence,
)
from parcel_intel.domain.trail import SourceKind
from parcel_intel.ports.candidate_review_source import CandidateReviewSource
from parcel_intel.ports.cut_candidate_source import CutCandidateSource
from parcel_intel.ports.errors import (
    CandidateReviewFileError,
    CutCandidateFileError,
    NetworkPriorityFileError,
    RecipientCatalogFileError,
)
from parcel_intel.ports.network_priority_source import NetworkPrioritySource
from parcel_intel.ports.recipient_catalog import RecipientCatalogSource

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_SOURCE_KINDS: tuple[str, ...] = get_args(SourceKind)

ConvergenceFn = Callable[[str, Sequence[ConvergenceStretch]], MunicipalConvergence]
"""`BuildConvergenceTablesUseCase(...).execute`."""

LegalStatusesFn = Callable[
    [str, Sequence[tuple[str, str, tuple[str, ...]]]],
    dict[str, tuple[PublishedLegalStatus, ...]],
]
"""`BuildIndicioLegalStatusesUseCase(...).execute`: (record_id, id público, piezas)."""

PROVISIONAL_REVIEW_REASON = (
    "la revisión es provisional (de prueba): rehaz la revisión antes de generar"
)
"""El texto de `generate_dossier` para una revisión de prueba (#571, CA8)."""

OutcomeStatus = Literal["informes", "sin_tramos_aprobados", "fallo"]


@dataclass(frozen=True)
class MunicipalReportOutcome:
    municipality_code: str
    status: OutcomeStatus
    reports: tuple[Report, ...] = ()  # solo con "informes", por `recipient_id`
    error: str | None = None  # solo con "fallo"; un motivo fijo
    assignments: tuple[RecipientAssignment, ...] = ()
    """Alineadas con `reports` (mismo orden y mismo principal). La carta (#571) necesita los
    nombres de las copias informativas, que `Report` solo guarda como ids."""


@dataclass(frozen=True)
class MunicipalReportsResult:
    outcomes: tuple[MunicipalReportOutcome, ...]  # por código de municipio
    indexes: tuple[ReportIndex, ...]  # por `recipient_id`

    @property
    def reports(self) -> tuple[Report, ...]:
        return tuple(r for o in self.outcomes for r in o.reports)

    @property
    def failed(self) -> bool:
        return any(o.status == "fallo" for o in self.outcomes)


class _Failure(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class BuildMunicipalReportUseCase:
    def __init__(
        self,
        candidates: CutCandidateSource,
        reviews: CandidateReviewSource,
        priorities: NetworkPrioritySource,
        recipients: RecipientCatalogSource,
        convergence: ConvergenceFn,
        legal_statuses: LegalStatusesFn,
    ) -> None:
        self._candidates = candidates
        self._reviews = reviews
        self._priorities = priorities
        self._recipients = recipients
        self._convergence = convergence
        self._legal_statuses = legal_statuses

    def execute(self, municipality_codes: Sequence[str]) -> MunicipalReportsResult:
        outcomes: list[MunicipalReportOutcome] = []
        catalog: RecipientCatalog | _Failure | None = None
        for code in sorted(set(municipality_codes)):
            try:
                approved = self._approved(code)
                if not approved:
                    outcomes.append(MunicipalReportOutcome(code, "sin_tramos_aprobados"))
                    continue
                if catalog is None:
                    catalog = self._load_catalog()
                if isinstance(catalog, _Failure):
                    raise catalog
                reports, assignments = self._reports(code, approved, catalog)
            except _Failure as failure:
                outcomes.append(MunicipalReportOutcome(code, "fallo", error=failure.reason))
                continue
            outcomes.append(
                MunicipalReportOutcome(code, "informes", reports=reports, assignments=assignments)
            )
        reports_all = tuple(r for o in outcomes for r in o.reports)
        return MunicipalReportsResult(tuple(outcomes), build_indexes(reports_all))

    def _load_catalog(self) -> RecipientCatalog | _Failure:
        try:
            return self._recipients.catalog()
        except RecipientCatalogFileError as error:
            return _Failure(f"catálogo de destinatarios: {error}")

    def _approved(self, code: str) -> tuple[ReviewedCandidate, ...]:
        """Aprobados vigentes. Una aprobación caducada o un fichero no válido fallan."""
        if not _MUNICIPALITY_RE.fullmatch(code):
            raise _Failure("el código de municipio no cumple ^[0-9]{5}$")
        try:
            candidates = self._candidates.get_report(code)
            reviews = self._reviews.reviews(code)
            if candidates is None:
                return ()
            if candidates.municipality_code != code:
                raise _Failure("el fichero de candidatos es de otro municipio")
            state = reconcile(candidates, reviews)
        except (CutCandidateFileError, CandidateReviewFileError) as error:
            raise _Failure(str(error)) from error
        except InvalidCandidateReviewError as error:
            raise _Failure(f"revisión no válida: {error}") from error
        if any(item.status == "stale" for item in state.candidates):
            raise _Failure("hay aprobaciones caducadas: la huella del candidato ya no coincide")
        approved = tuple(item for item in state.candidates if item.status == "approved")
        # #571 (CA8): una revisión de prueba no entra en un documento para la administración;
        # el mismo motivo que el dossier (#192, #237).
        if any(is_provisional_review(r.review_note) for item in approved for r in item.used):
            raise _Failure(PROVISIONAL_REVIEW_REASON)
        return approved

    def _reports(
        self, code: str, approved: tuple[ReviewedCandidate, ...], catalog: RecipientCatalog
    ) -> tuple[tuple[Report, ...], tuple[RecipientAssignment, ...]]:
        tables = self._tables(code, approved)
        legal = self._legal(code, approved)
        priorities = self._priority_by_id(code)
        groups: dict[str, list[ReportStretch]] = {}
        meta: dict[str, RecipientAssignment] = {}
        for item in approved:
            candidate = item.candidate
            cid = candidate.candidate_id
            table = tables[cid]
            try:
                competence = resolve_competence(
                    candidate.subject.source.kind, _corroborating(table)
                )
                assignment = assign_recipients(competence, code, catalog)
                score, reason = priorities(cid)
                stretch = ReportStretch(
                    candidate_id=cid,
                    conditions=candidate.conditions,
                    confidence=candidate.confidence,
                    competence_area=competence.area,
                    review_mode=item.mode or "simple",
                    priority_score=score,
                    priority_reason=reason,
                    evidence=StretchEvidence(_legal_state(legal.get(cid, ())), _maps(table)),
                )
            except CompetenceResolutionError as error:
                raise _Failure(f"tramo {cid}: {error}") from error
            except (InvalidRecipientError, InvalidMunicipalReportError) as error:
                raise _Failure(f"tramo {cid}: {error}") from error
            principal = assignment.principal.recipient_id
            groups.setdefault(principal, []).append(stretch)
            meta.setdefault(principal, assignment)
        try:
            reports = tuple(
                build_report(
                    recipient_id=rid,
                    recipient_name=meta[rid].principal.name,
                    municipality_code=code,
                    copy_recipient_ids=[c.recipient_id for c in meta[rid].informative_copies],
                    stretches=groups[rid],
                )
                for rid in sorted(groups)
            )
        except InvalidMunicipalReportError as error:
            raise _Failure(f"informe: {error}") from error
        return reports, tuple(meta[rid] for rid in sorted(groups))

    def _tables(
        self, code: str, approved: tuple[ReviewedCandidate, ...]
    ) -> dict[str, ConvergenceTable]:
        try:
            result = self._convergence(
                code, [stretch_from_candidate(item.candidate) for item in approved]
            )
        except ConvergenceNotComputableError as error:
            raise _Failure(f"tabla de convergencia: {error.reason}") from error
        tables: dict[str, ConvergenceTable] = {}
        for found in result.results:
            if found.table is None:
                raise _Failure(f"tramo {found.stretch_id}: tabla de convergencia: {found.failure}")
            tables[found.stretch_id] = found.table
        for item in approved:
            if item.candidate.candidate_id not in tables:
                raise _Failure(f"tramo {item.candidate.candidate_id}: sin tabla de convergencia")
        return tables

    def _legal(
        self, code: str, approved: tuple[ReviewedCandidate, ...]
    ) -> dict[str, tuple[PublishedLegalStatus, ...]]:
        """Estado jurídico de los tramos cuyo sujeto es una vía pecuaria."""
        indicios = [
            (
                item.candidate.candidate_id,
                item.candidate.candidate_id,
                (item.candidate.subject.trail_id,),
            )
            for item in approved
            if item.candidate.subject.source.kind == "via_pecuaria_oficial"
        ]
        try:
            return self._legal_statuses(code, indicios)
        except IndicioLegalStatusError as error:
            raise _Failure(f"estado jurídico: {error.reason}") from error

    def _priority_by_id(self, code: str) -> Callable[[str], tuple[int | None, str | None]]:
        try:
            report = self._priorities.get_report(code)
        except NetworkPriorityFileError as error:
            raise _Failure(f"prioridad de red: {error}") from error
        by_id: dict[str, NetworkPriority] = (
            {p.candidate_id: p for p in report.priorities} if report is not None else {}
        )

        def lookup(candidate_id: str) -> tuple[int | None, str | None]:
            if report is None:
                return None, NO_PRIORITY_FILE
            if report.status == "sin_datos":
                return None, report.reason or NO_PRIORITY_FILE
            found = by_id.get(candidate_id)
            if found is None:
                return None, NOT_IN_PRIORITY_REPORT
            if found.status == "sin_datos" or found.score is None:
                return None, found.reason or NO_PRIORITY_FILE
            return found.score, None

        return lookup


def _corroborating(table: ConvergenceTable) -> tuple[SourceKind, ...]:
    """Fuentes de trazado que aparecen en la tabla de convergencia del tramo."""
    kinds: list[SourceKind] = []
    for row in table.rows:
        if row.evidence_kind == "trazado" and row.value == "aparece":
            if row.source_key not in _SOURCE_KINDS:
                raise _Failure("tabla de convergencia con una fuente de trazado desconocida")
            kinds.append(row.source_key)  # type: ignore[arg-type]
    return tuple(kinds)


def _maps(table: ConvergenceTable) -> tuple[HistoricMapEvidence, ...]:
    by_source = {row.source_key: row for row in table.rows if row.evidence_kind == "trazado"}
    return tuple(
        HistoricMapEvidence(source, by_source[source].value, by_source[source].years)
        for source in HISTORIC_SOURCES
        if source in by_source
    )


def _legal_state(statuses: tuple[PublishedLegalStatus, ...]) -> TrailLegalState:
    """El estado de mayor prioridad entre las vías del tramo; sin elementos, `sin_datos`."""
    if not statuses:
        return "sin_datos"
    return min((s.state for s in statuses), key=TRAIL_LEGAL_STATES.index)

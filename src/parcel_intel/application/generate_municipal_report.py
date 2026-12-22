"""Caso de uso: generar en local los informes por destinatario en HTML (historia #571,
ADR 0162).

Flujo: marcas de la carta (#569) y de los textos del informe vigentes (si no, se niega antes
de leer nada) → `Report` por (destinatario, municipio) de #570 → dossier preparado de cada
tramo (#192, sin escribir) → carta aprobada → `ReportDocument` → `render_report` →
`check_dossier` sobre el cuerpo (los anexos ya vienen comprobados) → sink. Todo o nada por
informe; el lote sigue. Con varios municipios pedidos, un índice por destinatario, solo si se
escribieron todos sus informes del lote.

Los colaboradores de otras historias entran como funciones (sus casos de uso existentes). Los
motivos nombran la regla o el `candidate_id`, nunca el texto. Sin red, sin LLM, sin reloj.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from parcel_intel.application.build_municipal_report import (
    MunicipalReportOutcome,
    MunicipalReportsResult,
)
from parcel_intel.application.generate_dossier import PreparedDossier
from parcel_intel.domain.dossier import Dossier
from parcel_intel.domain.dossier_checks import check_dossier
from parcel_intel.domain.municipal_report import Report, build_indexes
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.published_candidate import CANDIDATE_PUBLISHABLE_MUNICIPALITIES
from parcel_intel.domain.report_document import (
    InvalidReportDocumentError,
    ReportAnnex,
    ReportDocument,
    ReportTextsNotApprovedError,
    annex_file_name,
    is_recipient_id,
    report_texts_approved,
)
from parcel_intel.domain.report_letter import (
    ReportLetterError,
    build_report_letter,
    report_letter_texts_approved,
    require_presentable,
)
from parcel_intel.domain.report_recipient import RecipientAssignment
from parcel_intel.domain.report_render import (
    ReportTooLargeError,
    check_report_size,
    render_report,
    render_report_index,
)
from parcel_intel.ports.errors import ReportSinkError
from parcel_intel.ports.report_sink import ReportSink

BuildReportsFn = Callable[[Sequence[str]], MunicipalReportsResult]
"""`BuildMunicipalReportUseCase.execute`."""

PrepareDossiersFn = Callable[[str, Sequence[str], date], tuple[PreparedDossier, ...]]
"""`GenerateDossierUseCase.prepare`."""

GenerationStatus = Literal["escrito", "sin_tramos_aprobados", "fallo"]

LETTER_NOT_APPROVED = "la carta no tiene el visto bueno del fundador"
TEXTS_NOT_APPROVED = "los textos del informe no tienen el visto bueno del fundador"
INVALID_RECIPIENT = "el destinatario no tiene un formato válido"
NO_REPORTS_FOR_RECIPIENT = "sin informes en los municipios pedidos"
INDEX_INCOMPLETE = "no se escribe el índice: falló algún informe de este destinatario"
UNKNOWN_MUNICIPALITY = "solo hay informe de municipios con código de Catastro verificado"


@dataclass(frozen=True)
class ReportGenerationOutcome:
    municipality_code: str
    recipient_id: str | None
    status: GenerationStatus
    path: str | None = None
    reason: str | None = None  # motivo fijo; nombra regla o candidate_id, nunca texto
    notes: tuple[str, ...] = ()  # avisos de los dossiers, «<candidate_id>: <nota>»


@dataclass(frozen=True)
class ReportGenerationResult:
    outcomes: tuple[ReportGenerationOutcome, ...]
    index_paths: tuple[str, ...] = ()
    index_failures: tuple[tuple[str, str], ...] = ()  # (recipient_id, motivo)
    recipient_failures: tuple[tuple[str, str], ...] = ()  # (id mostrado, motivo)

    @property
    def failed(self) -> bool:
        return (
            any(o.status == "fallo" for o in self.outcomes)
            or bool(self.index_failures)
            or bool(self.recipient_failures)
        )


class _ReportFailure(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class GenerateMunicipalReportUseCase:
    def __init__(
        self,
        build_reports: BuildReportsFn,
        prepare_dossiers: PrepareDossiersFn,
        sink: ReportSink,
        letter_validation: TextValidation | None,
        text_validation: TextValidation | None,
    ) -> None:
        self._build_reports = build_reports
        self._prepare_dossiers = prepare_dossiers
        self._sink = sink
        self._letter_validation = letter_validation
        self._text_validation = text_validation

    def execute(
        self,
        municipality_codes: Sequence[str],
        recipient_ids: Sequence[str],
        generated_on: date,
    ) -> ReportGenerationResult:
        """Lanza `ReportTextsNotApprovedError` sin leer nada si falta una marca (CA4)."""
        if not report_letter_texts_approved(self._letter_validation):
            raise ReportTextsNotApprovedError(LETTER_NOT_APPROVED)
        if not report_texts_approved(self._text_validation):
            raise ReportTextsNotApprovedError(TEXTS_NOT_APPROVED)
        wanted = tuple(dict.fromkeys(recipient_ids))
        invalid = tuple((_shown(r), INVALID_RECIPIENT) for r in wanted if not is_recipient_id(r))
        if invalid:
            return ReportGenerationResult(outcomes=(), recipient_failures=invalid)
        codes = tuple(dict.fromkeys(municipality_codes))
        built = self._build_reports(codes)
        outcomes: list[ReportGenerationOutcome] = []
        written: list[Report] = []
        failed_recipients: set[str] = set()
        seen_recipients: set[str] = set()
        for municipal in built.outcomes:
            if municipal.status == "sin_tramos_aprobados":
                outcomes.append(
                    ReportGenerationOutcome(
                        municipal.municipality_code, None, "sin_tramos_aprobados"
                    )
                )
                continue
            if municipal.status == "fallo":
                outcomes.append(
                    ReportGenerationOutcome(
                        municipal.municipality_code, None, "fallo", reason=municipal.error
                    )
                )
                continue
            for report, assignment in self._selected(municipal, wanted):
                seen_recipients.add(report.recipient_id)
                outcome = self._one(report, assignment, generated_on)
                outcomes.append(outcome)
                if outcome.status == "escrito":
                    written.append(report)
                else:
                    failed_recipients.add(report.recipient_id)
        missing = tuple(
            (rid, NO_REPORTS_FOR_RECIPIENT) for rid in wanted if rid not in seen_recipients
        )
        index_paths: list[str] = []
        index_failures: list[tuple[str, str]] = []
        if len(codes) > 1:
            self._indexes(written, failed_recipients, generated_on, index_paths, index_failures)
        return ReportGenerationResult(
            outcomes=tuple(outcomes),
            index_paths=tuple(index_paths),
            index_failures=tuple(index_failures),
            recipient_failures=missing,
        )

    @staticmethod
    def _selected(
        municipal: MunicipalReportOutcome, wanted: tuple[str, ...]
    ) -> list[tuple[Report, RecipientAssignment]]:
        pairs = list(zip(municipal.reports, municipal.assignments, strict=True))
        return [(r, a) for r, a in pairs if not wanted or r.recipient_id in wanted]

    def _one(
        self, report: Report, assignment: RecipientAssignment, generated_on: date
    ) -> ReportGenerationOutcome:
        code, rid = report.municipality_code, report.recipient_id
        try:
            document, notes = self._document(report, assignment, generated_on)
            body = render_report(document)
            _check_text(body, "el informe")
            for annex in document.annexes:  # ya comprobados al prepararlos; se repite (CA3, CA5)
                check_report_size(annex.html)
                _check_text(annex.html, f"el anexo {annex.number}")
            annexes = [(a.file_name, a.html) for a in document.annexes]
            path = self._sink.write_report(rid, code, body, annexes)
        except _ReportFailure as failure:
            return ReportGenerationOutcome(code, rid, "fallo", reason=failure.reason)
        except (InvalidReportDocumentError, ReportTooLargeError, ReportSinkError) as error:
            return ReportGenerationOutcome(code, rid, "fallo", reason=str(error))
        return ReportGenerationOutcome(code, rid, "escrito", path=path, notes=notes)

    def _document(
        self, report: Report, assignment: RecipientAssignment, generated_on: date
    ) -> tuple[ReportDocument, tuple[str, ...]]:
        code = report.municipality_code
        name = CANDIDATE_PUBLISHABLE_MUNICIPALITIES.get(code)
        if name is None:
            raise _ReportFailure(UNKNOWN_MUNICIPALITY)
        if assignment.principal.recipient_id != report.recipient_id:
            raise _ReportFailure("el destinatario de la carta no es el del informe")
        ids = [s.candidate_id for s in report.stretches]
        prepared = {p.candidate_id: p for p in self._prepare_dossiers(code, ids, generated_on)}
        dossiers: list[Dossier] = []
        annexes: list[ReportAnnex] = []
        notes: list[str] = []
        for number, candidate_id in enumerate(ids, start=1):
            item = prepared.get(candidate_id)
            if item is None:
                raise _ReportFailure(f"tramo {candidate_id}: sin dossier preparado")
            if item.dossier is None or item.html is None:
                raise _ReportFailure(f"tramo {candidate_id}: {item.reason}")
            dossiers.append(item.dossier)
            annexes.append(
                ReportAnnex(
                    number=number,
                    candidate_id=candidate_id,
                    file_name=annex_file_name(code, number, candidate_id),
                    html=item.html,
                )
            )
            notes.extend(f"{candidate_id}: {note}" for note in item.notes)
        try:
            letter = require_presentable(
                build_report_letter(
                    assignment,
                    name,
                    len(ids),
                    generated_on,
                    validation=self._letter_validation,
                )
            )
        except ReportLetterError as error:
            raise _ReportFailure(f"carta: {error.reason}") from error
        document = ReportDocument(
            report=report,
            letter=letter,
            municipality_name=name,
            generated_on=generated_on,
            dossiers=tuple(dossiers),
            annexes=tuple(annexes),
        )
        return document, tuple(notes)

    def _indexes(
        self,
        written: list[Report],
        failed_recipients: set[str],
        generated_on: date,
        index_paths: list[str],
        index_failures: list[tuple[str, str]],
    ) -> None:
        for rid in sorted(failed_recipients):  # CA12: ni un índice parcial
            index_failures.append((rid, INDEX_INCOMPLETE))
        for index in build_indexes(written):
            rid = index.recipient_id
            if rid in failed_recipients:
                continue
            codes = [e.municipality_code for e in index.entries]
            names = {c: CANDIDATE_PUBLISHABLE_MUNICIPALITIES[c] for c in codes}
            files = {c: f"{c}.html" for c in codes}
            try:
                body = render_report_index(index, generated_on, names, files)
                _check_text(body, "el índice")
                index_paths.append(self._sink.write_index(rid, body))
            except _ReportFailure as failure:
                index_failures.append((rid, failure.reason))
            except (ReportTooLargeError, ReportSinkError) as error:
                index_failures.append((rid, str(error)))


def _check_text(document: str, what: str) -> None:
    """`check_dossier` entero; un fallo nombra las reglas, nunca el texto (CA3)."""
    violations = check_dossier(document)
    if violations:
        rules = ", ".join(sorted({v.rule for v in violations}))
        raise _ReportFailure(f"{what} incumple las comprobaciones de texto: {rules}")


def _shown(recipient_id: str) -> str:
    return recipient_id if is_recipient_id(recipient_id) else "(no válido)"

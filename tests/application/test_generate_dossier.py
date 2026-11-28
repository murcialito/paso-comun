"""Caso de uso `GenerateDossierUseCase` (historia #192) con dobles en memoria."""

import dataclasses
from datetime import UTC, date, datetime

from parcel_intel.application.generate_dossier import DossierBatchResult, GenerateDossierUseCase
from parcel_intel.domain.candidate_review import CandidateReview, candidate_fingerprint
from parcel_intel.domain.cut_candidate import MunicipalCutCandidateReport
from parcel_intel.ports.errors import (
    CandidateReviewFileError,
    CutCandidateFileError,
    DossierSinkError,
)
from tests.fixtures.candidatos_revision import generar

INE = generar.INE
APPROVED = generar.candidates()["aprobado"]
DATE = date(2026, 11, 28)


class _Candidates:
    def __init__(self, report: MunicipalCutCandidateReport | Exception | None) -> None:
        self._report = report

    def get_report(self, municipality_code: str) -> MunicipalCutCandidateReport | None:
        if isinstance(self._report, Exception):
            raise self._report
        return self._report


class _Reviews:
    def __init__(self, reviews: tuple[CandidateReview, ...] | Exception) -> None:
        self._reviews = reviews

    def reviews(self, municipality_code: str) -> tuple[CandidateReview, ...]:
        if isinstance(self._reviews, Exception):
            raise self._reviews
        return self._reviews


class _Sink:
    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[tuple[str, str]] = []
        self._error = error

    def write(self, municipality_code: str, candidate_id: str, html: str) -> str:
        if self._error is not None:
            raise self._error
        self.calls.append((municipality_code, candidate_id))
        return "ruta"


def _approval(note: str | None = "Revisado contra la ortofoto.") -> CandidateReview:
    return CandidateReview(
        APPROVED.candidate_id,
        "approved",
        reviewed_by="revisora",
        reviewed_at=datetime(2026, 11, 28, tzinfo=UTC),
        review_note=note,
        candidate_sha256=candidate_fingerprint(APPROVED),
    )


def _run(
    sink: _Sink,
    ids: list[str],
    *,
    reviews: tuple[CandidateReview, ...] | Exception | None = None,
    report: MunicipalCutCandidateReport | Exception | None = None,
    code: str = INE,
) -> DossierBatchResult:
    use_case = GenerateDossierUseCase(
        _Candidates(generar.report() if report is None else report),
        _Reviews((_approval(),) if reviews is None else reviews),
        sink,
    )
    return use_case.execute(code, ids, DATE)


def test_aprobado_se_escribe_y_se_deduplican_ids() -> None:
    sink = _Sink()
    result = _run(sink, [APPROVED.candidate_id, APPROVED.candidate_id])
    assert sink.calls == [(INE, APPROVED.candidate_id)]
    assert len(result.generated) == 1 and not result.failed


def test_nota_provisional_se_niega_sin_citar_la_nota() -> None:
    sink = _Sink()
    result = _run(sink, [APPROVED.candidate_id], reviews=(_approval("Provisional, de prueba"),))
    (outcome,) = result.failed
    assert sink.calls == []
    assert outcome.reason is not None and "provisional" in outcome.reason
    assert "Provisional, de prueba" not in outcome.reason


def test_sin_nota_no_es_provisional() -> None:
    assert _run(_Sink(), [APPROVED.candidate_id], reviews=(_approval(None),)).generated


def test_identificador_no_valido_no_se_repite() -> None:
    result = _run(_Sink(), ["../../etc"])
    (outcome,) = result.failed
    assert "etc" not in outcome.candidate_id and "etc" not in (outcome.reason or "")


def test_municipio_no_verificado_falla_todo() -> None:
    sink = _Sink()
    result = _run(sink, [APPROVED.candidate_id], code="28999")
    assert len(result.failed) == 1 and sink.calls == []


def test_sin_fichero_de_candidatos_o_ficheros_rotos() -> None:
    sink = _Sink()
    report = generar.report()
    cases: list[tuple[MunicipalCutCandidateReport | Exception | None, tuple[()] | Exception]] = [
        (None, ()),
        (CutCandidateFileError("x", "roto"), ()),
        (report, CandidateReviewFileError("x", "roto")),
        (dataclasses.replace(report, municipality_code="28999"), ()),
    ]
    for found, reviews in cases:
        use_case = GenerateDossierUseCase(_Candidates(found), _Reviews(reviews), sink)
        result = use_case.execute(INE, [APPROVED.candidate_id], DATE)
        assert len(result.failed) == 1
    assert sink.calls == []


def test_fallo_del_sink_es_fallo_del_tramo() -> None:
    result = _run(_Sink(DossierSinkError("disco lleno")), [APPROVED.candidate_id])
    (outcome,) = result.failed
    assert outcome.reason is not None and "disco lleno" in outcome.reason

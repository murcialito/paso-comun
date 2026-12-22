"""Caso de uso `trasladar-revisiones` con dobles (historia #847, ADR 0148). Datos sintéticos."""

from typing import Any

from parcel_intel.application.transfer_reviews import TransferReviews
from parcel_intel.domain.candidate_review import CandidateReviewSet
from parcel_intel.domain.field_check import FieldCheckSet
from parcel_intel.domain.indicio_package import PublishedIndicioFile
from parcel_intel.domain.indicio_review import IndicioReview, IndicioReviewSet
from parcel_intel.domain.review_transfer import ReviewTransferFile
from parcel_intel.ports.errors import IndicioReviewFileError, ReviewTransferFileError
from tests.fixtures import traslados as tr
from tests.fixtures.indicios_revision import published_file
from tests.fixtures.traslados import NEW_CRITERION, OLD_CRITERION, Spec

INE = tr.INE
A1, A2, B1 = "a000000000000001", "a000000000000002", "b000000000000001"
I1, I2, J1 = "c000000000000001", "c000000000000002", "d000000000000001"


class _Source:
    def __init__(self, file: PublishedIndicioFile | None) -> None:
        self._file = file

    def read(self, municipality_code: str) -> PublishedIndicioFile | None:
        return self._file


class _Reviews:
    def __init__(self, result: IndicioReviewSet | Exception) -> None:
        self._result = result

    def reviews(self, municipality_code: str) -> Any:
        if isinstance(self._result, Exception):
            raise self._result
        return self._result


class _Candidates:
    def reviews(self, municipality_code: str) -> CandidateReviewSet:
        return CandidateReviewSet()


class _Checks:
    def checks(self, municipality_code: str) -> FieldCheckSet:
        return FieldCheckSet()


class _Sink:
    def __init__(self, error: Exception | None = None) -> None:
        self.written: list[ReviewTransferFile] = []
        self._error = error

    def write(self, document: ReviewTransferFile) -> str:
        if self._error is not None:
            raise self._error
        self.written.append(document)
        return f"{document.collection}/{document.municipality_code}/traslados/x.json"


def _use_case(
    old: list[Spec], new: list[Spec], reviews: Any, sink: _Sink | None = None
) -> tuple[TransferReviews, _Sink]:
    sink = sink or _Sink()
    use_case = TransferReviews(
        old_indicios=_Source(published_file(tr.document(old, OLD_CRITERION))),
        new_indicios=_Source(published_file(tr.document(new, NEW_CRITERION))),
        old_candidates=None,
        new_candidates=None,
        indicio_reviews=_Reviews(reviews),
        candidate_reviews=_Candidates(),
        field_checks=_Checks(),
        sink=sink,
        date="2026-12-21",
    )
    return use_case, sink


def _approval(spec: Spec) -> IndicioReview:
    (item,) = tr.items([spec])
    return tr.review(item)


def test_traslada_y_resume_por_coleccion_sin_ids() -> None:
    old = [Spec(A1, I1), Spec(A2, I2)]
    new = [Spec(B1, J1, previous=(I1,))]
    reviews = IndicioReviewSet((_approval(old[0]), _approval(old[1])))
    use_case, sink = _use_case(old, new, reviews)
    (result,) = use_case.execute([INE])
    assert result.outcome == "trasladado"
    (summary,) = result.summaries()
    assert (summary.collection, summary.transferred, summary.by_reason) == (
        "indicios",
        1,
        (("sin_pareja", 1),),
    )
    (document,) = sink.written
    assert (document.origin_criterion, document.target_criterion) == (OLD_CRITERION, NEW_CRITERION)
    assert document.previous_candidates is None


def test_sin_revisiones_o_con_el_mismo_id_no_escribe_nada() -> None:
    same = [Spec(A1, I1)]
    use_case, sink = _use_case(same, same, IndicioReviewSet((_approval(same[0]),)))
    (result,) = use_case.execute([INE])
    assert result.outcome == "sin_cambios" and sink.written == []
    use_case, sink = _use_case(same, [Spec(B1, J1)], IndicioReviewSet())
    assert use_case.execute([INE])[0].outcome == "sin_cambios"


def test_fallos_con_el_detalle_sin_ruta() -> None:
    error = IndicioReviewFileError("/ruta/secreta", "revisión 1: motivo fijo")
    use_case, _ = _use_case([Spec(A1, I1)], [Spec(B1, J1)], error)
    (result,) = use_case.execute([INE])
    assert (result.outcome, result.error) == ("fallo", "revisión 1: motivo fijo")
    old = [Spec(A1, I1)]
    sink = _Sink(ReviewTransferFileError("/ruta", "el fichero de traslado ya existe"))
    use_case, _ = _use_case(
        old, [Spec(B1, J1, previous=(I1,))], IndicioReviewSet((_approval(old[0]),)), sink
    )
    (result,) = use_case.execute([INE])
    assert result.outcome == "fallo" and result.error is not None and "/ruta" not in result.error

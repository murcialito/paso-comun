"""Caso de uso `trasladar-revisiones` con dobles (historia #847, ADR 0148). Datos sintéticos."""

from dataclasses import replace
from typing import Any

from parcel_intel.application.transfer_reviews import TransferReviews
from parcel_intel.domain.candidate_review import CandidateReviewSet
from parcel_intel.domain.field_check import FieldCheckSet
from parcel_intel.domain.indicio_package import PublishedIndicioFile
from parcel_intel.domain.indicio_review import IndicioReview, IndicioReviewSet
from parcel_intel.domain.infrastructure_crossing import (
    StoredInfrastructureCrossing,
    StoredInfrastructureCrossings,
)
from parcel_intel.domain.review_transfer import (
    ReviewTransferFile,
    TransferElement,
)
from parcel_intel.domain.review_transfer_elements import candidate_element
from parcel_intel.ports.errors import (
    IndicioReviewFileError,
    InfrastructureCrossingFileError,
    ReviewTransferFileError,
)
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

    def exists(self, document: ReviewTransferFile) -> bool:
        return False

    def write(self, document: ReviewTransferFile) -> str:
        if self._error is not None:
            raise self._error
        self.written.append(document)
        return f"{document.collection}/{document.municipality_code}/traslados/x.json"


def _use_case(
    old: list[Spec],
    new: list[Spec],
    reviews: Any,
    sink: _Sink | None = None,
    crossings: Any = None,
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
        crossings=crossings,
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


class _Crossings:
    def __init__(self, result: StoredInfrastructureCrossings | Exception | None) -> None:
        self._result = result

    def read(self, municipality_code: str) -> StoredInfrastructureCrossings | None:
        if isinstance(self._result, Exception):
            raise self._result
        return self._result


def _stored(*crossings: StoredInfrastructureCrossing) -> StoredInfrastructureCrossings:
    return StoredInfrastructureCrossings(INE, "retirada_trozos@3", "a" * 64, 0, crossings)


def _crossing(
    indicio: str, route: str | None, km: tuple[tuple[float, float], ...], origin: str = "red_ign"
) -> StoredInfrastructureCrossing:
    return StoredInfrastructureCrossing(
        indicio,
        route,
        km,
        50.0,
        (-3.4, 40.1),
        origin=origin,  # type: ignore[arg-type]
        previous_ids=(I1, I2),
    )


def test_852_retirado_por_cruce_con_y_sin_eje_y_sin_tocar_las_revisiones() -> None:
    """CA5 y CA6 de #852: con eje, la mitad de los km en un cruce de cualquier origen; sin eje,
    el indicio nuevo con cruce que no se publica."""
    old = [Spec(A1, I1, km=(0.0, 1.0)), Spec(A2, I2, km=None, via=None)]
    new = [Spec(B1, J1, previous=(I1,), km=(5.0, 6.0))]
    reviews = IndicioReviewSet((_approval(old[0]), _approval(old[1])))
    stored = _stored(
        _crossing(J1, tr.VIA, ((0.0, 600.0),), origin="planeamiento"),
        _crossing("d000000000000002", None, (), origin="red_ign"),
    )
    use_case, sink = _use_case(old, new, reviews, crossings=_Crossings(stored))
    (result,) = use_case.execute([INE])
    (summary,) = result.summaries()
    assert summary.by_reason == (("retirado_por_cruce", 2),)
    assert {n.origin_id: n.reason for n in sink.written[0].no_transfers} == {
        A1: "retirado_por_cruce",
        A2: "retirado_por_cruce",
    }
    # Con el indicio sin eje publicado en la colección nueva, vuelve el motivo de siempre.
    published = [*new, Spec("b000000000000002", "d000000000000002", km=None, via=None)]
    use_case, sink = _use_case(old, published, reviews, crossings=_Crossings(stored))
    use_case.execute([INE])
    assert {n.origin_id: n.reason for n in sink.written[0].no_transfers} == {
        A1: "retirado_por_cruce",
        A2: "sin_pareja",
    }


def test_852_sin_fichero_de_cruces_el_motivo_es_el_de_antes_y_se_avisa() -> None:
    old = [Spec(A1, I1)]
    new = [Spec(B1, J1, previous=(I1,), km=(5.0, 6.0))]
    reviews = IndicioReviewSet((_approval(old[0]),))
    use_case, sink = _use_case(old, new, reviews, crossings=_Crossings(None))
    (result,) = use_case.execute([INE])
    assert [n.reason for n in sink.written[0].no_transfers] == ["solape_insuficiente"]
    assert len(result.notes) == 1 and "retirado_por_cruce" in result.notes[0]
    use_case, _ = _use_case(old, new, reviews)  # sin fuente: sin aviso
    assert use_case.execute([INE])[0].notes == ()
    bad = InfrastructureCrossingFileError("fichero de cruces: de otro formato")
    use_case, _ = _use_case(old, new, reviews, crossings=_Crossings(bad))
    (result,) = use_case.execute([INE])
    assert (result.outcome, result.error) == ("fallo", "fichero de cruces: de otro formato")


def test_mismo_id_con_otra_huella_se_traslada_con_solape_y_sin_el_no() -> None:
    """Enmienda 2026-12-23 del ADR 0148 §4: un candidato vigente que conserva el id con otra
    huella se traslada si pasa la prueba de correspondencia; sin ella sale en `sin_traslado`;
    con la misma huella no se toca."""
    use_case, _ = _use_case([Spec(A1, I1)], [Spec(A1, I1)], IndicioReviewSet())
    old_c = tr.candidate("VP-1", 0, 0, 200)
    moved = tr.candidate("VP-1", 0, 400, 200)  # mismo id forzado, sin solape con el viejo
    sha_o, sha_n = "1" * 64, "2" * 64

    def run(new_element: TransferElement, vigent: set[str]) -> ReviewTransferFile | None:
        return use_case._file(
            INE, "candidatos", [candidate_element(old_c, sha_o)], [new_element], vigent, vigent,
            "c-old", "c-new", same_id_transfer=True,
        )  # fmt: skip

    id_ = old_c.candidate_id
    file = run(candidate_element(old_c, sha_n), {id_})
    assert file is not None and [(t.origin_id, t.target_id) for t in file.transfers] == [(id_, id_)]
    assert (file.transfers[0].origin_fingerprint, file.transfers[0].target_fingerprint) == (
        sha_o,
        sha_n,
    )
    assert run(candidate_element(old_c, sha_o), {id_}) is None
    other = replace(candidate_element(moved, sha_n), element_id=id_)
    file = run(other, {id_})
    assert file is not None and file.transfers == ()
    assert [(n.origin_id, n.reason) for n in file.no_transfers] == [(id_, "solape_insuficiente")]

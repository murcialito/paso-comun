from datetime import datetime

from parcel_intel.application.list_indicio_reviews import (
    REPUBLISH_HINT,
    ListIndicioReviewsUseCase,
    MunicipalIndicioReviewListing,
)
from parcel_intel.domain.indicio_package import PublishedIndicioFile
from parcel_intel.domain.indicio_review import IndicioReview, IndicioReviewSet
from parcel_intel.ports.errors import IndicioReviewFileError, PublishedIndicioFileError
from tests.fixtures.indicios_revision import INDICIO_AB, INE, published_file


class _Source:
    def __init__(self, file: PublishedIndicioFile | None, error: Exception | None = None) -> None:
        self._file = file
        self._error = error

    def read(self, municipality_code: str) -> PublishedIndicioFile | None:
        if self._error is not None:
            raise self._error
        return self._file


class _Reviews:
    def __init__(self, result: IndicioReviewSet, error: Exception | None = None) -> None:
        self._result = result
        self._error = error

    def reviews(self, municipality_code: str) -> IndicioReviewSet:
        if self._error is not None:
            raise self._error
        return self._result


def _orphan_set() -> IndicioReviewSet:
    review = IndicioReview(
        tramo_id="8888888888888888",
        indicio="7777777777777777",
        status="approved",
        reviewed_by="ana",
        reviewed_at=datetime.fromisoformat("2026-12-03T10:00:00+01:00"),
        indicio_sha256="a" * 64,
    )
    return IndicioReviewSet((review,))


def _run(source: _Source, reviews: _Reviews, code: str = INE) -> MunicipalIndicioReviewListing:
    return ListIndicioReviewsUseCase(source, reviews).execute([code])[0]


def test_listado_sin_revisiones_no_falla() -> None:
    listing = _run(_Source(published_file()), _Reviews(IndicioReviewSet()))
    assert listing.outcome == "listado"
    assert not listing.failed
    assert listing.state is not None and len(listing.state.indicios) == 4


def test_sin_fichero_publicado_no_es_fallo() -> None:
    listing = _run(_Source(None), _Reviews(IndicioReviewSet()))
    assert (listing.outcome, listing.failed) == ("sin_indicios", False)


def test_sin_fichero_con_revisiones_son_huerfanas_indicio_retirado() -> None:
    listing = _run(_Source(None), _Reviews(_orphan_set()))
    assert listing.outcome == "sin_indicios"
    assert listing.failed
    assert listing.state is not None
    assert [o.reason for o in listing.state.orphans] == ["indicio_retirado"]


def test_formato_anterior_falla_con_la_pista() -> None:
    file = published_file()
    old = PublishedIndicioFile(
        municipality_code=file.municipality_code,
        municipality_name=file.municipality_name,
        format=None,
        notice=file.notice,
        attribution=file.attribution,
        provenance=file.provenance,
        features=file.features,
    )
    listing = _run(_Source(old), _Reviews(IndicioReviewSet()))
    assert listing.outcome == "fallo"
    assert listing.error is not None and REPUBLISH_HINT in listing.error


def test_fichero_publicado_ilegible_falla_con_la_pista() -> None:
    listing = _run(
        _Source(None, PublishedIndicioFileError("el fichero publicado no es un JSON legible")),
        _Reviews(IndicioReviewSet()),
    )
    assert listing.outcome == "fallo"
    assert listing.error is not None and REPUBLISH_HINT in listing.error


def test_fallo_de_revisiones_usa_el_detalle_sin_ruta() -> None:
    error = IndicioReviewFileError("/ruta/secreta", "revisiones/ana.json: tramo repetido")
    listing = _run(_Source(published_file()), _Reviews(IndicioReviewSet(), error))
    assert listing.error == "revisiones/ana.json: tramo repetido"


def test_codigo_no_valido_falla_sin_leer_nada() -> None:
    listing = _run(_Source(None, RuntimeError("no debe leerse")), _Reviews(IndicioReviewSet()), "x")
    assert listing.outcome == "fallo"


def test_un_municipio_que_falla_no_frena_el_lote() -> None:
    use_case = ListIndicioReviewsUseCase(_Source(published_file()), _Reviews(IndicioReviewSet()))
    first, second = use_case.execute(["abc", INE])
    assert (first.outcome, second.outcome) == ("fallo", "listado")
    assert INDICIO_AB  # la fixture sigue siendo la de #563

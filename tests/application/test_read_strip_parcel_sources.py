"""Caso de uso de la lectura por tramo de las señales de franja (historia #467)."""

import pytest

from parcel_intel.application import read_strip_parcel_sources as uc
from parcel_intel.application.build_indicio_legal_statuses import (
    REASON_LAYER_INVALID,
    REASON_LAYER_MISMATCH,
    REASON_LAYER_MISSING,
    REASON_LAYER_OUTDATED,
)
from parcel_intel.application.read_strip_parcel_sources import (
    ReadStripParcelSourcesUseCase,
    StripParcelSourcesError,
)
from parcel_intel.domain.published_legal_status import REASON_UNKNOWN_TYPE
from parcel_intel.ports.errors import (
    LivestockTrailLayerOutdatedError,
    TrailLayerFileError,
    TrailLayerUnavailableError,
)
from tests.legal_status_publication_support import FakePieces
from tests.strip_sources_support import (
    CATASTRO_PROVENANCE,
    SIGPAC_PROVENANCE,
    FakeSignals,
    catastro_file,
    invalid_signals,
    piece,
    signal,
    sigpac_file,
)

LAYER = (
    piece("VP-1"),
    piece("VP-2"),
    piece("ANEJO", trail_type="Abrevadero"),
    piece("VP3"),
)


def use_case(
    catastro: FakeSignals | None = None,
    sigpac: FakeSignals | None = None,
    pieces: FakePieces | None = None,
) -> ReadStripParcelSourcesUseCase:
    return ReadStripParcelSourcesUseCase(
        pieces or FakePieces(LAYER),
        catastro or FakeSignals(catastro_file(signal("VP-1"), signal("VP-2"), signal("VP3"))),
        sigpac or FakeSignals(sigpac_file(signal("VP-1"))),
    )


def test_ca2_convergente_solo_catastro_y_tramo_convergente() -> None:
    result = use_case().execute("28043", [("t1", ("VP-1", "VP-2"))])
    tramo = result["t1"]
    assert [(p.piece_id, p.coincidence) for p in tramo.pieces] == [
        ("VP-1", "convergente"),
        ("VP-2", "solo_catastro"),
    ]
    assert tramo.convergent
    assert tramo.catastro_provenance == (CATASTRO_PROVENANCE,)
    assert tramo.sigpac_provenance == (SIGPAC_PROVENANCE,)
    assert (tramo.catastro_method, tramo.sigpac_method) == (
        "parcela_en_franja@1",
        "ocupacion_franja_sigpac@1",
    )
    assert tramo.pieces[0].name == "Vía VP-1"


def test_ca3_sin_fichero_de_catastro_o_de_sigpac() -> None:
    result = use_case(catastro=FakeSignals(None), sigpac=FakeSignals(None)).execute(
        "28043", [("t1", ("VP-1",))]
    )
    only = result["t1"].pieces[0]
    assert (only.catastro.value, only.catastro.reason) == (
        "sin_cobertura",
        uc.REASON_NO_CATASTRO_FILE,
    )
    assert (only.sigpac.value, only.sigpac.reason) == ("sin_cobertura", uc.REASON_NO_SIGPAC_FILE)
    assert only.coincidence == "no_comparable"
    assert result["t1"].catastro_provenance == () and result["t1"].catastro_method is None


def test_ca3_pieza_sin_datos_es_sin_cobertura_nunca_sin_indicio() -> None:
    catastro = FakeSignals(
        catastro_file(signal("VP-1", "sin_datos"), signal("VP-2"), signal("VP3"))
    )
    result = use_case(catastro=catastro).execute("28043", [("t1", ("VP-1",))])
    assert result["t1"].pieces[0].catastro.value == "sin_cobertura"


def test_sigpac_sin_la_pieza_es_sin_indicio() -> None:
    result = use_case().execute("28043", [("t1", ("VP-2",))])
    assert result["t1"].pieces[0].sigpac.value == "sin_indicio"


def test_ca9_sin_piezas_via_no_lee_nada() -> None:
    boom = AssertionError("no debe leerse")
    pieces, catastro, sigpac = (
        FakePieces(error=boom),
        FakeSignals(None, boom),
        FakeSignals(None, boom),
    )
    case = ReadStripParcelSourcesUseCase(pieces, catastro, sigpac)
    assert case.execute("28043", []) == {}
    assert case.execute("28043", [("t1", ())]) == {}
    assert pieces.calls == [] and catastro.calls == [] and sigpac.calls == []


def test_ca9_solo_anejos_lee_la_capa_pero_no_los_ficheros() -> None:
    pieces = FakePieces(LAYER)
    boom = AssertionError("no debe leerse")
    case = ReadStripParcelSourcesUseCase(pieces, FakeSignals(None, boom), FakeSignals(None, boom))
    assert case.execute("28043", [("t1", ("ANEJO",))]) == {}
    assert pieces.calls == ["28043"]


def test_un_tramo_de_solo_anejos_no_aparece() -> None:
    result = use_case().execute("28043", [("t1", ("ANEJO",)), ("t2", ("VP-1", "ANEJO", "VP-1"))])
    assert list(result) == ["t2"]
    assert [p.piece_id for p in result["t2"].pieces] == ["VP-1"]


def test_cada_fichero_se_lee_una_vez() -> None:
    catastro, sigpac = (
        FakeSignals(catastro_file(signal("VP-1"), signal("VP-2"), signal("VP3"))),
        FakeSignals(None),
    )
    use_case(catastro=catastro, sigpac=sigpac).execute("28043", [("a", ("VP-1",)), ("b", ("VP3",))])
    assert catastro.calls == ["28043"] and sigpac.calls == ["28043"]


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (TrailLayerUnavailableError("via_pecuaria_oficial", "28043", "x"), REASON_LAYER_MISSING),
        (LivestockTrailLayerOutdatedError("28043"), REASON_LAYER_OUTDATED),
        (TrailLayerFileError("/ruta/secreta.geojson"), REASON_LAYER_INVALID),
    ],
)
def test_ca8_errores_de_capa_con_motivo_fijo(error: Exception, reason: str) -> None:
    with pytest.raises(StripParcelSourcesError) as caught:
        use_case(pieces=FakePieces(error=error)).execute("28043", [("t1", ("VP-1",))])
    assert caught.value.reason == reason
    assert "secreta" not in str(caught.value)


def test_ca8_id_que_no_esta_en_la_capa() -> None:
    with pytest.raises(StripParcelSourcesError) as caught:
        use_case().execute("28043", [("t1", ("XX-SECRETO",))])
    assert caught.value.reason == REASON_LAYER_MISMATCH
    assert "SECRETO" not in str(caught.value)


def test_ca8_tipo_desconocido() -> None:
    layer = (piece("VP-1", trail_type="Rareza"),)
    with pytest.raises(StripParcelSourcesError) as caught:
        use_case(pieces=FakePieces(layer)).execute("28043", [("t1", ("VP-1",))])
    assert caught.value.reason == REASON_UNKNOWN_TYPE


@pytest.mark.parametrize(
    "file",
    [
        catastro_file(signal("VP-1"), signal("VP-2")),  # falta una pieza `via`
        catastro_file(signal("VP-1"), signal("VP-2"), signal("VP3"), signal("OTRA")),  # sobra
        catastro_file(signal("VP-1"), signal("VP-2"), signal("VP3", code="CAMBIADO")),
        catastro_file(signal("VP-1"), signal("VP-2"), signal("VP3", name="Otro nombre")),
        catastro_file(signal("VP-1"), signal("VP-2"), signal("VP3"), signal("ANEJO")),  # un anejo
    ],
)
def test_ca8_fichero_de_catastro_que_no_casa(file: object) -> None:
    from parcel_intel.domain.strip_parcel_sources import StripSignalFile

    assert isinstance(file, StripSignalFile)
    with pytest.raises(StripParcelSourcesError) as caught:
        use_case(catastro=FakeSignals(file)).execute("28043", [("t1", ("VP-1",))])
    assert caught.value.reason == uc.REASON_CATASTRO_MISMATCH
    assert "parcela-en-franja" in caught.value.reason
    for value in ("OTRA", "CAMBIADO", "Otro nombre", "ANEJO"):
        assert value not in str(caught.value)


@pytest.mark.parametrize(
    "file",
    [
        sigpac_file(signal("INEXISTENTE")),
        sigpac_file(signal("ANEJO")),
        sigpac_file(signal("VP-1", code="CAMBIADO")),
        sigpac_file(signal("VP-1", name="Otro")),
    ],
)
def test_ca8_fichero_de_sigpac_que_no_casa(file: object) -> None:
    from parcel_intel.domain.strip_parcel_sources import StripSignalFile

    assert isinstance(file, StripSignalFile)
    with pytest.raises(StripParcelSourcesError) as caught:
        use_case(sigpac=FakeSignals(file)).execute("28043", [("t1", ("VP-1",))])
    assert caught.value.reason == uc.REASON_SIGPAC_MISMATCH
    assert "INEXISTENTE" not in str(caught.value)


def test_ca8_fichero_no_valido_de_cada_senal() -> None:
    with pytest.raises(StripParcelSourcesError) as caught:
        use_case(catastro=invalid_signals()).execute("28043", [("t1", ("VP-1",))])
    assert caught.value.reason == uc.REASON_CATASTRO_INVALID
    with pytest.raises(StripParcelSourcesError) as caught:
        use_case(sigpac=invalid_signals()).execute("28043", [("t1", ("VP-1",))])
    assert caught.value.reason == uc.REASON_SIGPAC_INVALID


def test_ca6_dos_ejecuciones_dan_lo_mismo() -> None:
    first = use_case().execute("28043", [("t1", ("VP-2", "VP-1")), ("t2", ("VP3",))])
    second = use_case().execute("28043", [("t1", ("VP-1", "VP-2")), ("t2", ("VP3",))])
    assert first == second

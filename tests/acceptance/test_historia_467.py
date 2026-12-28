"""Historia #467: lectura por tramo de las señales de parcela en la franja (sección pública de
Catastro y convergencia interna con SIGPAC). ADR 0089.

Todo sintético y sin red, salvo CA7, que usa las fixtures reales de #36 (IDEM) ya grabadas.
"""

import dataclasses
import json
import socket
import typing
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.parcel_strip_files import GeoJsonParcelStripReader
from parcel_intel.adapters.road_layer_files.livestock_trail_writer import layer_to_geojson_text
from parcel_intel.application import read_strip_parcel_sources as uc
from parcel_intel.application.read_strip_parcel_sources import (
    ReadStripParcelSourcesUseCase,
    StripParcelSourcesError,
)
from parcel_intel.domain import convergence
from parcel_intel.domain import strip_parcel_sources as sps
from parcel_intel.domain.convergence import CONVERGENCE_WARNING, VALUE_TEXT
from parcel_intel.domain.livestock_trail import UnknownLivestockTrailTypeError, livestock_trail_role
from parcel_intel.domain.municipal_livestock_trails import livestock_trail_piece_ids
from parcel_intel.domain.ownership_terms import OWNERSHIP_TERMS
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.public_card import BANNED_WORDS, CATASTRO_ATTRIBUTION
from parcel_intel.domain.width_signal import piece_ids
from tests.legal_status_publication_support import FakePieces
from tests.municipal_layer_fixtures import prepare_cache
from tests.parcel_strip_support import clipped, layer_of, strip_piece
from tests.strip_sources_support import (
    CATASTRO_PROVENANCE,
    OLDER_CATASTRO_PROVENANCE,
    FakeSignals,
    catastro_file,
    invalid_signals,
    piece,
    signal,
    sigpac_file,
)

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

LAYER = (piece("VP-1"), piece("VP-2"), piece("ANEJO", trail_type="Abrevadero"))


def _use_case(
    catastro: FakeSignals | None = None,
    sigpac: FakeSignals | None = None,
    pieces: FakePieces | None = None,
) -> ReadStripParcelSourcesUseCase:
    return ReadStripParcelSourcesUseCase(
        pieces or FakePieces(LAYER),
        catastro or FakeSignals(catastro_file(signal("VP-1"), signal("VP-2"))),
        sigpac or FakeSignals(sigpac_file(signal("VP-1"))),
    )


def _public(tramo: sps.TramoStripSources) -> dict[str, object]:
    section = sps.public_strip_parcel_section(tramo)
    assert section is not None
    return sps.public_strip_parcel_section_properties(section)


def _dump(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def test_ca1_seccion_publica_con_indicio() -> None:
    """Dado un tramo cuya pieza `via` sale `indicio` en el fichero de #443, cuando se construye
    la sección pública, entonces `valor` es `indicio` y `titulo` y `texto` son literalmente los
    aprobados; `cita` lleva la fecha más antigua; `aviso` y `atribucion` no cambian; sin
    geometría, confianza ni fracción."""
    catastro = FakeSignals(
        catastro_file(
            signal("VP-1", confidence="alta", fraction=0.77),
            signal("VP-2"),
            provenance=(CATASTRO_PROVENANCE, OLDER_CATASTRO_PROVENANCE),
        )
    )
    tramo = _use_case(catastro=catastro).execute("28043", [("t", ("VP-1",))])["t"]
    properties = _public(tramo)
    assert properties["valor"] == "indicio"
    assert properties["titulo"] == "Qué fuentes muestran parcelas dentro de la franja"
    assert properties["texto"] == (
        "Según Catastro, parte de la franja de este tramo cae en parcelas que no figuran "
        "como camino. Indicio a verificar, no es un dictamen"
    )
    assert properties["cita"] == "Dirección General del Catastro, 04/03/2026"
    assert properties["aviso"] == CONVERGENCE_WARNING
    assert properties["atribucion"] == CATASTRO_ATTRIBUTION
    assert set(properties) == {"titulo", "valor", "texto", "cita", "atribucion", "aviso", "metodo"}
    assert "0.77" not in _dump(properties) and "alta" not in str(properties["texto"])


def test_ca2_convergente_solo_catastro_y_tabla_de_verdad() -> None:
    """Dado un tramo con dos piezas, A con `indicio` en #443 y en #241 y B con `indicio` solo en
    #443, entonces A es `convergente`, B `solo_catastro` y el tramo `convergent`; la tabla de
    verdad de `coincidence` completa; ninguna entidad de lectura lleva geometría, usos ni
    referencias."""
    tramo = _use_case().execute("28043", [("t", ("VP-1", "VP-2"))])["t"]
    assert [(p.piece_id, p.coincidence) for p in tramo.pieces] == [
        ("VP-1", "convergente"),
        ("VP-2", "solo_catastro"),
    ]
    assert tramo.convergent
    expected = {
        ("indicio", "indicio"): "convergente",
        ("indicio", "sin_indicio"): "solo_catastro",
        ("sin_indicio", "indicio"): "solo_sigpac",
        ("sin_indicio", "sin_indicio"): "ninguna",
    }
    values: tuple[sps.SourceValue, ...] = (
        "indicio",
        "sin_indicio",
        "no_evaluable",
        "sin_cobertura",
    )
    for c in values:
        for s in values:
            got = sps.coincidence_of(
                sps.SourceReading(c, None, None, None), sps.SourceReading(s, None, None, None)
            )
            assert got == expected.get((c, s), "no_comparable")
    names: set[str] = set()
    for cls in (sps.SourceReading, sps.PieceStripSources, sps.TramoStripSources, sps.PieceSignal):
        hints = typing.get_type_hints(cls)
        names |= set(hints)
        names |= {str(h) for h in hints.values()}
    joined = " ".join(names).lower()
    for forbidden in ("geometry", "usos", "recinto", "reference", "referencia"):
        assert forbidden not in joined


def test_ca3_sin_datos_es_sin_cobertura_nunca_sin_indicio() -> None:
    """Dado un tramo sin datos de Catastro (pieza `sin_datos` o sin fichero), la lectura es
    `sin_cobertura` y la sección sale «Sin cobertura» sin cita; sin fichero de SIGPAC, su
    lectura es `sin_cobertura` y la coincidencia `no_comparable`."""
    con_pieza = catastro_file(signal("VP-1", "sin_datos"), signal("VP-2"))
    sin_fichero = FakeSignals(None)
    for catastro in (FakeSignals(con_pieza), sin_fichero):
        tramo = _use_case(catastro=catastro).execute("28043", [("t", ("VP-1",))])["t"]
        assert tramo.pieces[0].catastro.value == "sin_cobertura"
        properties = _public(tramo)
        assert properties["valor"] == "sin_cobertura"
        assert properties["texto"] == VALUE_TEXT["sin_cobertura"] == "Sin cobertura"
        assert properties["cita"] is None
    sin_sigpac = _use_case(sigpac=FakeSignals(None)).execute("28043", [("t", ("VP-1",))])["t"]
    assert sin_sigpac.pieces[0].sigpac.value == "sin_cobertura"
    assert sin_sigpac.pieces[0].coincidence == "no_comparable"


def test_ca4_la_salida_publica_no_nombra_sigpac_ni_terminos_vetados() -> None:
    """Ninguna salida pública contiene «SIGPAC», «recinto», referencia catastral, términos de
    titularidad ni palabras vetadas; la entidad pública no tiene campos de SIGPAC; cambiar la
    lectura de SIGPAC no cambia la sección, byte a byte."""
    with_sigpac = _use_case().execute("28043", [("t", ("VP-1",))])["t"]
    without = _use_case(sigpac=FakeSignals(None)).execute("28043", [("t", ("VP-1",))])["t"]
    empty = _use_case(sigpac=FakeSignals(sigpac_file())).execute("28043", [("t", ("VP-1",))])["t"]
    dumps = {_dump(_public(t)) for t in (with_sigpac, without, empty)}
    assert len(dumps) == 1
    text = dumps.pop()
    folded = text.casefold()
    assert "sigpac" not in folded and "recinto" not in folded
    assert not CADASTRAL_REFERENCE_RE.search(text)
    for word in (*BANNED_WORDS, *OWNERSHIP_TERMS):
        assert word.casefold() not in folded
    fields = {f.name for f in dataclasses.fields(sps.PublicStripParcelSection)}
    assert not any("sigpac" in name or "enclosure" in name for name in fields)


def test_ca5_la_tabla_de_convergencia_no_cambia() -> None:
    """La huella de la tabla actual sigue validada, `CONVERGENCE_METHOD` es `convergencia_fuentes`
    v2 y los títulos son distintos."""
    assert (
        convergence.compute_convergence_text_hash()
        == convergence.CONVERGENCE_TEXT_VALIDATION.text_hash
    )
    assert convergence.CONVERGENCE_METHOD.identifier == "convergencia_fuentes"
    assert convergence.CONVERGENCE_METHOD.version == 2
    assert convergence.CONVERGENCE_TITLE != sps.STRIP_PARCELS_TITLE


def test_ca6_determinista_y_sin_red(monkeypatch: pytest.MonkeyPatch) -> None:
    """Dos ejecuciones dan las mismas lecturas y el mismo diccionario serializado byte a byte,
    sin red."""

    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("no debe usarse la red")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    tramos = [("t1", ("VP-1", "VP-2")), ("t2", ("VP-2",))]
    first = _use_case().execute("28043", tramos)
    second = _use_case().execute("28043", list(reversed(tramos)))
    assert first == second
    assert _dump(_public(first["t1"])) == _dump(_public(second["t1"]))


def _derived_ids(layer_pieces: tuple[typing.Any, ...]) -> dict[str, tuple[str, str]]:
    """`id` -> (codigo_via, nombre) de la capa derivada que escribe el escritor de #83."""
    layer = layer_of(*layer_pieces)
    data = json.loads(layer_to_geojson_text(layer))
    return {
        f["id"]: (f["properties"]["codigo_via"], f["properties"]["nombre"])
        for f in data["features"]
    }


def _signal_ids(layer_pieces: tuple[typing.Any, ...]) -> dict[str, tuple[str, str]]:
    """Lo mismo, calculado como lo hace #443 (`piece_ids` sobre las `via`)."""
    via = [
        p
        for p in layer_pieces
        if livestock_trail_role(p.source.trail_type, p.source.trail_code) == "via"
    ]
    ids = piece_ids([p.source.trail_code for p in via])
    return {i: (p.source.trail_code, p.source.name) for i, p in zip(ids, via, strict=True)}


def test_ca7_ids_que_casan_con_las_fixtures_reales(tmp_path: Path) -> None:
    """Dadas las fixtures reales de #36, los ids de las piezas `via` calculados como #443
    coinciden, con el mismo `codigo_via` y `nombre`, con los de la capa derivada."""
    layers = prepare_cache(tmp_path, date(2026, 11, 30))
    assert any(layer.municipality.ine_code == "28043" for layer in layers)
    checked = 0
    for layer in layers:
        derived = _derived_ids(layer.trails)
        # Los ids de la capa derivada se calculan sobre todas las piezas (también anejos).
        assert derived.keys() == set(livestock_trail_piece_ids(layer.trails))
        try:
            signals = _signal_ids(layer.trails)
        except UnknownLivestockTrailTypeError:
            # Chinchón trae un `DS_TIPO` que la tabla cerrada no recoge: #443 tampoco la
            # evalúa (falla igual), así que no hay ids de señal que comparar.
            assert layer.municipality.ine_code != "28043"
            continue
        for piece_id, identity in signals.items():
            assert derived[piece_id] == identity
            checked += 1
    assert checked > 0


def test_ca7_codigo_partido_con_un_anejo_intercalado() -> None:
    """Con un `CD_VP` partido en varias piezas y un anejo intercalado, los ids siguen casando."""
    pieces = (
        strip_piece("2899901"),
        clipped("2899902", strip_piece("X").geometry, trail_type="Abrevadero"),
        strip_piece("2899901", dx=1000.0),
        strip_piece("2899903"),
    )
    derived = _derived_ids(pieces)
    signals = _signal_ids(pieces)
    assert set(signals) == {"2899901-1", "2899901-2", "2899903"}
    for piece_id, identity in signals.items():
        assert derived[piece_id] == identity


@pytest.mark.parametrize(
    ("catastro", "sigpac"),
    [
        (catastro_file(signal("VP-1"), signal("OTRA")), None),  # un id que no está en la capa
        (catastro_file(signal("VP-1", code="CAMBIADO"), signal("VP-2")), None),
        (catastro_file(signal("VP-1", name="Otro"), signal("VP-2")), None),
        (catastro_file(signal("VP-1")), None),  # conjunto de piezas distinto
        (None, sigpac_file(signal("OTRA"))),
        (None, sigpac_file(signal("VP-1", name="Otro"))),
    ],
)
def test_ca8_fichero_que_no_casa(catastro: typing.Any, sigpac: typing.Any) -> None:
    """Dado un fichero de #443 o de #241 que no casa, el caso de uso lanza
    `StripParcelSourcesError` con un motivo fijo que pide regenerar, sin repetir valores."""
    case = _use_case(
        catastro=FakeSignals(catastro) if catastro else None,
        sigpac=FakeSignals(sigpac) if sigpac else None,
    )
    with pytest.raises(StripParcelSourcesError) as caught:
        case.execute("28043", [("t", ("VP-1",))])
    assert "regenera" in caught.value.reason
    for value in ("OTRA", "CAMBIADO", "Otro"):
        assert value not in str(caught.value)


def test_ca8_otros_fallos() -> None:
    """También con JSON no válido, otro municipio o método (error del lector), capa ausente,
    anterior a #399 o no válida y un `DS_TIPO` desconocido."""
    for case in (_use_case(catastro=invalid_signals()), _use_case(sigpac=invalid_signals())):
        with pytest.raises(StripParcelSourcesError):
            case.execute("28043", [("t", ("VP-1",))])
    from parcel_intel.ports.errors import (
        LivestockTrailLayerOutdatedError,
        TrailLayerFileError,
        TrailLayerUnavailableError,
    )

    for error in (
        TrailLayerUnavailableError("via_pecuaria_oficial", "28043", "x"),
        LivestockTrailLayerOutdatedError("28043"),
        TrailLayerFileError("ruta"),
    ):
        with pytest.raises(StripParcelSourcesError):
            _use_case(pieces=FakePieces(error=error)).execute("28043", [("t", ("VP-1",))])
    with pytest.raises(StripParcelSourcesError):
        _use_case(pieces=FakePieces((piece("VP-1", trail_type="Rareza"),))).execute(
            "28043", [("t", ("VP-1",))]
        )


def test_ca8_lector_con_otro_municipio_o_metodo(tmp_path: Path) -> None:
    """Un fichero de otro municipio o método no es válido para el lector."""
    from parcel_intel.ports.errors import StripSignalFileError

    (tmp_path / "28043.geojson").write_text("{}", encoding="utf-8")
    with pytest.raises(StripSignalFileError):
        GeoJsonParcelStripReader(tmp_path).read("28043")


def test_ca9_lectura_perezosa() -> None:
    """Dados unos tramos sin ninguna pieza `via`, no se lee la capa ni ningún fichero de señal;
    un tramo de solo anejos no aparece."""
    boom = AssertionError("no debe leerse")
    pieces, catastro, sigpac = (
        FakePieces(error=boom),
        FakeSignals(None, boom),
        FakeSignals(None, boom),
    )
    case = ReadStripParcelSourcesUseCase(pieces, catastro, sigpac)
    assert case.execute("28043", []) == {}
    assert case.execute("28043", [("t", ())]) == {}
    assert not pieces.calls and not catastro.calls and not sigpac.calls
    only_anejos = FakePieces(LAYER)
    case = ReadStripParcelSourcesUseCase(
        only_anejos, FakeSignals(None, boom), FakeSignals(None, boom)
    )
    assert case.execute("28043", [("t", ("ANEJO",))]) == {}


def test_ca10_ida_y_vuelta_con_los_escritores() -> None:
    """Los lectores devuelven lo que escribieron los escritores de #443 y #241 (ver
    `tests/adapters/test_parcel_strip_reader.py` y
    `tests/adapters/strip_occupation_files/test_geojson_reader.py`); aquí, el contrato de
    campos del resultado: el lector de SIGPAC no expone `usos`."""
    names = {f.name for f in dataclasses.fields(sps.StripSignalFile)}
    names |= {f.name for f in dataclasses.fields(sps.PieceSignal)}
    assert {"usos", "uses", "geometry"}.isdisjoint(names)


def test_ca11_huella_y_aprobacion_del_texto() -> None:
    """`compute_strip_parcels_text_hash() == STRIP_PARCELS_TEXT_VALIDATION.text_hash`, con la URL
    y la fecha del comentario del fundador."""
    validation = sps.STRIP_PARCELS_TEXT_VALIDATION
    assert sps.compute_strip_parcels_text_hash() == validation.text_hash
    assert validation.validated_by_founder == date(2026, 12, 1)
    assert validation.validation_url == (
        "https://github.com/murcialito/paso-comun/issues/445#issuecomment-7302917477"
    )
    assert uc.REASON_CATASTRO_MISMATCH  # el caso de uso se importa desde application

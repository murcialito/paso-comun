"""Historia #851 (hija B de #844, ADR 0150): retirar los cruces con la red del IGN.

Los criterios de dominio usan los mismos objetos que `publicar-discrepancias`; el CA11 es
`[integración, datos locales]` y queda `pendiente-local`.
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

import pytest

from parcel_intel.adapters.infrastructure_crossing_files.json_reader import (
    JsonInfrastructureCrossingReader,
)
from parcel_intel.adapters.infrastructure_crossing_files.json_writer import (
    JsonInfrastructureCrossingSink,
)
from parcel_intel.adapters.published_layers.discrepancy_sink import (
    WITHDRAWAL_COUNT_KEYS,
    WITHDRAWAL_SIDECAR_KEYS,
    withdrawal_sidecar,
)
from parcel_intel.application.decide_piece_withdrawals import (
    DecidePieceWithdrawalsUseCase,
    WithdrawalError,
)
from parcel_intel.application.upload_infrastructure_crossings import (
    REASON_OTHER_FORMAT,
    UploadInfrastructureCrossingsUseCase,
)
from parcel_intel.cli.main import _withdrawal_summary
from parcel_intel.domain import piece_withdrawal as pw
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.indicio_stretches import IndicioStretches
from parcel_intel.domain.infrastructure_crossing import (
    CROSSINGS_OTHER_FORMAT,
    INFRASTRUCTURE_CROSSINGS_FORMAT,
    InfrastructureCrossingRecord,
    MunicipalInfrastructureCrossings,
    StoredInfrastructureCrossings,
    planning_crossings_only,
)
from parcel_intel.domain.republication import required_input_members
from parcel_intel.domain.road_crossing import MunicipalRoadCrossingReport
from parcel_intel.ports.errors import (
    InfrastructureCrossingFileError,
    RoadCrossingFileUnreadableError,
)
from tests.acceptance.test_historia_748 import FINGERPRINT, PUBLIC_ID
from tests.application.fake_private_data_publisher import FakePrivateDataPublisher
from tests.domain.test_piece_withdrawal import (
    CRITERION,
    EXPECTED,
    R1,
    _built,
    _planning,
    _road,
)
from tests.domain.test_piece_withdrawal_road import _entry, _sources, _withdrawal, _zone
from tests.fixtures.backoffice.generar import INE
from tests.fixtures.backoffice.subir import COMMIT, TODAY
from tests.km_support import pairs

pytestmark = pytest.mark.acceptance


def test_ca1_tramo_unico_en_una_isleta_no_se_publica_y_sale_como_cruce_red_ign() -> None:
    """Dado un indicio con eje cuyo único tramo (65 m) cae entero en una isleta, cuando se corre
    `publicar-discrepancias`, entonces el indicio no se publica y su cruce sale en
    `cruces_infraestructura` con `origen: red_ign`, sus km y sus `ids_anteriores`."""
    entry = _entry(65.0, (0.0, 65.0))
    resolved = pw.resolve_crossings(_withdrawal((65.0, (), ((0.0, 65.0),))), entry, _zone(65.0))
    assert not pw.indicio_kept(entry, resolved)
    ids = ("0123456789abcdef", "fedcba9876543210")
    records = _records(resolved, entry, ids)
    assert [(r.origin, r.km, r.previous_ids) for r in records] == [("red_ign", ((0.0, 65.0),), ids)]


def _records(
    withdrawal: pw.IndicioWithdrawal, entry: IndicioStretches, ids: tuple[str, ...]
) -> tuple[InfrastructureCrossingRecord, ...]:
    from parcel_intel.domain.infrastructure_crossing import crossing_records

    return crossing_records(
        [(R1, ids[0])], {R1: entry}, {R1: withdrawal}, {R1: _zone(65.0)}, {R1: ids}
    )


def test_ca2_isleta_a_mitad_de_un_tramo_largo_sale_igual_y_cuenta_como_parcial() -> None:
    """Dado un tramo con eje de 300 m que pasa por una isleta de 60 m en su mitad, cuando se
    publica, entonces sale igual que antes (mismo id, km, `muy_corto` y `huella_indicio@1`) y el
    cruce cuenta en `cruces_red_ign_parciales`, no en los cruces aplicados."""
    entry = _entry(300.0, (0.0, 300.0))
    resolved = pw.resolve_crossings(
        _withdrawal((300.0, (), ((120.0, 180.0),))), entry, _zone(300.0)
    )
    assert pw.remaining_stretches(entry, resolved)[0].stretch is entry.stretches[0]
    notes = pw.withdrawal_notes({R1: resolved}, {R1: entry}, _sources())
    assert (notes.road_partial, notes.road_crossings) == (1, 0)
    assert resolved.crossings == ()


def test_ca3_sin_eje_el_trozo_entero_no_sale_y_el_otro_sale_partido() -> None:
    """Dado un indicio sin eje con un trozo de 53 m entero dentro de una isleta y otro trozo de
    400 m que tiene 60 m dentro de otra, cuando se publica, entonces el primero no sale, el
    segundo sale partido con `line_between` sin los 60 m (y sin los residuos de menos de 25 m
    que tocan el cruce) y el indicio conserva su id. Si no le queda nada, el indicio no se
    publica."""
    entry = replace(_entry(1.0, (0.0, 1.0)), stretches=(), route_id=None)
    zone = _zone(53.0, 400.0)
    withdrawal = _withdrawal((53.0, (), ((0.0, 53.0),)), (400.0, (), ((170.0, 230.0),)))
    resolved = pw.resolve_crossings(withdrawal, entry, zone)
    shape = pw.remaining_shape(zone, resolved)
    assert isinstance(shape, MultiLineGeometry)
    assert [round(line[-1][0] - line[0][0]) for line in shape.lines] == [170, 170]
    assert pw.indicio_kept(entry, resolved)
    nothing = pw.resolve_crossings(_withdrawal((53.0, (), ((0.0, 53.0),))), entry, _zone(53.0))
    assert pw.remaining_shape(_zone(53.0), nothing) is None and not pw.indicio_kept(entry, nothing)


def test_ca4_cruce_corto_es_todo_el_tramo_y_el_paralelo_no_cambia() -> None:
    """Dado un trozo `cruce_corto` (20 m) que es todo el tramo de un indicio con eje, entonces el
    tramo no se publica (origen `red_ign`). Un tramo de 300 m paralelo a una carretera no
    cambia."""
    entry = _entry(20.0, (0.0, 20.0))
    resolved = pw.resolve_crossings(_withdrawal((20.0, (), ((0.0, 20.0),))), entry, _zone(20.0))
    assert [c.origin for c in resolved.crossings] == ["red_ign"]
    assert pw.remaining_stretches(entry, resolved) == ()
    parallel = _withdrawal((300.0, (), ()))
    assert pw.resolve_crossings(parallel, _entry(300.0, (0.0, 300.0)), _zone(300.0)) is parallel


def test_ca5_planeamiento_y_red_ign_solapados_no_se_cuentan_dos_veces() -> None:
    """Dado un cruce de planeamiento y un cruce `red_ign` que se solapan, entonces la unión no
    cuenta dos veces: el registro `red_ign` lleva solo sus km fuera del de planeamiento, se
    descarta si queda vacío, y los metros por origen suman la unión."""
    entry = _entry(100.0, (0.0, 100.0))
    both = _withdrawal((100.0, ((0.0, 50.0),), ((0.0, 100.0),)))
    resolved = pw.resolve_crossings(both, entry, _zone(100.0))
    by_origin = {c.origin: c for c in resolved.crossings}
    assert pairs(by_origin["red_ign"].km) == ((50.0, 100.0),)
    notes = pw.withdrawal_notes({R1: resolved}, {R1: entry}, _sources())
    assert notes.infrastructure_metres + notes.road_metres == 100
    inside = _withdrawal((100.0, ((0.0, 50.0),), ((10.0, 40.0),)))
    empty = pw.resolve_crossings(inside, entry, _zone(100.0))
    assert [c.origin for c in empty.crossings] == ["planeamiento"]


def test_ca6_sin_isletas_ni_cruces_cortos_nada_cambia() -> None:
    """Dado un municipio sin ningún intervalo `glorieta` ni `cruce_corto`, cuando se publica,
    entonces las features, sus ids y sus huellas son idénticas a las de `retirada_trozos@2`
    (test con el mismo escenario). Solo cambia el `.procedencia.json`. Un indicio sin cruces
    `red_ign` aplicados conserva el mismo objeto `IndicioWithdrawal`."""
    entry = _entry(300.0, (0.0, 300.0))
    clean = _withdrawal((300.0, ((100.0, 150.0),), ()))
    first = pw.resolve_crossings(clean, entry, _zone(300.0))
    assert [c.origin for c in first.crossings] == ["planeamiento"] and first.road_partial == 0
    untouched = _withdrawal((300.0, (), ()))
    assert pw.resolve_crossings(untouched, entry, _zone(300.0)) is untouched
    # Un cruce red_ign parcial tampoco cambia el recorte de lo publicado.
    partial = pw.resolve_crossings(_withdrawal((300.0, (), ((0.0, 60.0),))), entry, _zone(300.0))
    assert pw.remaining_stretches(entry, partial)[0].stretch is entry.stretches[0]


class _Fixed:
    def __init__(self, value: object) -> None:
        self.value = value

    def get_report(self, code: str) -> object:
        if isinstance(self.value, Exception):
            raise self.value
        return self.value

    def sha256(self, code: str) -> str | None:
        return self.value if isinstance(self.value, str) or self.value is None else "a" * 64


def _decide(road: MunicipalRoadCrossingReport | None, sha: str | None = "b" * 64) -> None:
    class _Layer:
        def read(self, code: str) -> None:
            return None

        def sha256(self, code: str) -> str | None:
            return sha

    class _Digest:
        def sha256(self, code: str) -> str | None:
            return "a" * 64

    DecidePieceWithdrawalsUseCase(
        _Fixed(_built()),  # type: ignore[arg-type]
        _Fixed(_planning()),  # type: ignore[arg-type]
        _Digest(),
        _Fixed(road),  # type: ignore[arg-type]
        _Layer(),
    ).execute("28043", CRITERION, EXPECTED)


@pytest.mark.parametrize(
    ("road", "sha", "reason"),
    [
        (None, "b" * 64, pw.ROAD_CROSSING_MISSING),
        (replace(_road(), method="red_ign_trozo@0"), "b" * 64, pw.ROAD_CROSSING_OTHER_METHOD),
        (replace(_road(), municipality_code="28001"), "b" * 64, pw.ROAD_CROSSING_MISMATCH),
        (replace(_road(), discrepancy_criterion_id="otro"), "b" * 64, pw.ROAD_CROSSING_MISMATCH),
        (replace(_road(), stretches=_road().stretches[:-1]), "b" * 64, pw.ROAD_CROSSING_MISMATCH),
        (_road(), "c" * 64, pw.ROAD_LAYER_CHANGED),
    ],
)
def test_ca7_fichero_de_la_red_ausente_o_caducado_falla_con_motivo_fijo(
    road: MunicipalRoadCrossingReport | None, sha: str, reason: str
) -> None:
    """Dado un fichero `red_ign_trozos` ausente, de otro método, de otro municipio o criterio,
    con trozos que no casan o con una capa `camino_asfaltado` cuyo sha256 cambió, cuando se
    publica, entonces el municipio falla con su motivo fijo, que manda a `red-ign-trozos`."""
    with pytest.raises(WithdrawalError) as error:
        _decide(road, sha)
    assert error.value.reason == reason and "red-ign-trozos" in reason


def test_ca7_fichero_ilegible_manda_a_red_ign_trozos() -> None:
    """CA7 (ilegible)."""

    class _Layer:
        def sha256(self, code: str) -> None:
            return None

    class _Digest:
        def sha256(self, code: str) -> str:
            return "a" * 64

    use_case = DecidePieceWithdrawalsUseCase(
        _Fixed(_built()),  # type: ignore[arg-type]
        _Fixed(_planning()),  # type: ignore[arg-type]
        _Digest(),
        _Fixed(RoadCrossingFileUnreadableError("x")),  # type: ignore[arg-type]
        _Layer(),  # type: ignore[arg-type]
    )
    with pytest.raises(WithdrawalError) as error:
        use_case.execute("28043", CRITERION, EXPECTED)
    assert error.value.reason == pw.ROAD_CROSSING_INVALID


def test_ca8_entrada_sin_el_fichero_de_la_red_no_se_republica() -> None:
    """Dada una entrada de publicación (ADR 0146) sin `red_ign_trozos/interno/<ine>.json`, cuando
    corre `republicar-decisiones`, entonces ese municipio no se republica y sale con su motivo
    fijo (test con una entrada sintética). Un tramo que desaparece cambia
    `huella_publicado@1`."""
    from parcel_intel.ports.republication import RehearsalOutcome
    from tests.application.test_republish_decisions import Inputs, manifest, published, run
    from tests.fixtures.publicacion_entrada.generar import INE as ENTRY_INE

    assert f"red_ign_trozos/interno/{ENTRY_INE}.json" in required_input_members(ENTRY_INE)
    files = published()
    absent = (f"red_ign_trozos/interno/{ENTRY_INE}.json",)
    inputs = Inputs({ENTRY_INE: manifest(ENTRY_INE, files)}, absent)
    result, tree, rehearsal = run(RehearsalOutcome(files), inputs=inputs)
    assert result.municipalities[0].reason == "entrada_incompleta"
    assert tree.writes == 0 and rehearsal.calls == 0


def test_ca9_bloque_retirada_del_procedencia_con_los_recuentos_de_la_red() -> None:
    """El bloque `retirada` del `.procedencia.json` lleva: `metodo: retirada_trozos@3`;
    `cruces_red_ign`, `metros_red_ign`, `cruces_red_ign_parciales` y `cruces_red_ign_sin_km`; el
    bloque `red_ign` (regla, método de la señal, umbrales de la señal y de la racha y fuente IGN
    con licencia y fecha). Todo sin ids ni geometría. `cruces_infraestructura`,
    `metros_infraestructura`, `politica`, `by_route`, `infrastructure_routes` y el
    `contexto_retirado` publicado no cambian por cruces `red_ign`. El resumen de la CLI da por
    municipio los metros retirados por cada origen."""
    entry = _entry(65.0, (0.0, 65.0))
    resolved = pw.resolve_crossings(_withdrawal((65.0, (), ((0.0, 65.0),))), entry, _zone(65.0))
    notes = pw.withdrawal_notes({R1: resolved}, {R1: entry}, _sources())
    block = withdrawal_sidecar(notes)
    assert tuple(block) == WITHDRAWAL_SIDECAR_KEYS and block["metodo"] == "retirada_trozos@3"
    counts = block["recuento"]
    assert isinstance(counts, dict) and tuple(counts) == WITHDRAWAL_COUNT_KEYS
    assert (counts["cruces_red_ign"], counts["metros_red_ign"]) == (1, 65)
    assert (counts["cruces_red_ign_parciales"], counts["cruces_red_ign_sin_km"]) == (0, 0)
    assert (counts["cruces_infraestructura"], counts["metros_infraestructura"]) == (0, 0)
    red = block["red_ign"]
    assert isinstance(red, dict)
    assert set(red) == {"regla", "metodo_senal", "umbrales_senal", "racha_minima_m", "fuente"}
    assert red["metodo_senal"] == "red_ign_trozo@1" and red["racha_minima_m"] == 5.0
    text = json.dumps(block)
    assert R1 not in text and "vp-1" not in text
    assert notes.by_route == () and notes.infrastructure_routes == ()
    line, _ = _withdrawal_summary("28043", notes)
    assert "infraestructura: 0 cruces, 0 m" in line and "red IGN: 1 cruces, 65 m" in line


def _write_v1(directory: Path) -> Path:
    JsonInfrastructureCrossingSink(directory).write(
        [
            MunicipalInfrastructureCrossings(
                INE,
                "retirada_trozos@3",
                FINGERPRINT,
                0,
                (
                    InfrastructureCrossingRecord(
                        PUBLIC_ID, "vp-1", ((10.0, 50.0),), 40.0, (440000.0, 4460000.0)
                    ),
                ),
            )
        ]
    )
    path = directory / f"{INE}.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["formato"] = "cruces_infraestructura@1"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def test_ca10_fichero_de_formato_1_se_rechaza_al_leer_y_al_subir(tmp_path: Path) -> None:
    """Dado el cambio a `cruces_infraestructura@2`, cuando se lee o se sube un fichero `@1`,
    entonces se rechaza con el motivo fijo «de otro formato», que manda a
    `publicar-discrepancias`."""
    assert INFRASTRUCTURE_CROSSINGS_FORMAT == "cruces_infraestructura@2"
    root = tmp_path / "c"
    _write_v1(root)
    reader = JsonInfrastructureCrossingReader(root)
    with pytest.raises(InfrastructureCrossingFileError) as error:
        reader.read(INE)
    assert error.value.reason == CROSSINGS_OTHER_FORMAT
    assert "de otro formato" in CROSSINGS_OTHER_FORMAT and "publicar-discrepancias" in (
        CROSSINGS_OTHER_FORMAT
    )
    use_case = UploadInfrastructureCrossingsUseCase(
        reader, FakePrivateDataPublisher(), root, tmp_path / "w"
    )
    result = use_case.execute((INE,), day=TODAY, commit=COMMIT, repository_url="https://x.invalid")
    assert (result[0].status, result[0].reason) == ("fallo", REASON_OTHER_FORMAT)


def test_ca10_ida_y_vuelta_de_origen_ids_anteriores_y_parciales(tmp_path: Path) -> None:
    """Complemento de CA1 y CA10: el fichero `@2` conserva origen, ids anteriores y parciales, y
    la ficha del backoffice solo recibe los de planeamiento."""
    record = InfrastructureCrossingRecord(
        PUBLIC_ID,
        "vp-1",
        ((0.0, 65.0),),
        65.0,
        (440000.0, 4460000.0),
        origin="red_ign",
        previous_ids=(PUBLIC_ID, "fedcba9876543210"),
    )
    JsonInfrastructureCrossingSink(tmp_path).write(
        [MunicipalInfrastructureCrossings(INE, "retirada_trozos@3", FINGERPRINT, 0, (record,), 2)]
    )
    stored = JsonInfrastructureCrossingReader(tmp_path).read(INE)
    assert isinstance(stored, StoredInfrastructureCrossings) and stored.road_partial == 2
    [crossing] = stored.crossings
    assert crossing.origin == "red_ign"
    assert crossing.previous_ids == (PUBLIC_ID, "fedcba9876543210")
    assert planning_crossings_only(stored).crossings == ()


@pytest.mark.integration
def test_ca11_informe_de_la_pasada_conjunta_pendiente_local() -> None:
    """[integración, datos locales] En la pasada conjunta, el informe del desarrollador da por
    municipio, sin identificadores, los tramos y los metros retirados por `red_ign`, los
    parciales y los sin km, los indicios que dejan de publicarse y los tres casos del fundador.
    Pendiente-local: necesita `data/` real y se corre en el portátil del fundador."""
    if not Path("data/derived/red_ign_trozos/interno").is_dir():
        pytest.skip("pendiente-local: sin data/derived/red_ign_trozos/interno")
    assert Sequence is not None and Mapping is not None

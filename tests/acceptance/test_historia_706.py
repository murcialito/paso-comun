"""Historia #706: los trozos de indicio en suelo de infraestructuras quedan solo en uso interno
(ADR 0130).

Fixtures sintéticas en EPSG:25830, salvo CA8. Las pasadas por `publicar-discrepancias`
reutilizan el escenario de #459 y las señales sintéticas de #416, con el fichero de
planeamiento por trozo editado para poner cruces; las de `planeamiento-trozos`, el escenario de
#415 con un polígono de suelo de infraestructuras.
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import json
import math
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.discrepancy_files import GeoJsonDiscrepancyReportReader
from parcel_intel.adapters.published_layers.discrepancy_sink import (
    WITHDRAWAL_COUNT_KEYS,
    WITHDRAWAL_SIDECAR_KEYS,
    withdrawal_sidecar,
)
from parcel_intel.adapters.shapely_geometry.line_zone_cover import (
    ShapelyLineZoneCover,
    ShapelyLineZoneIntervals,
)
from parcel_intel.application.assess_planning_stretches import AssessPlanningStretchesUseCase
from parcel_intel.domain.built_zone import BuiltZoneAssessment, StretchBuiltZone, line_length
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry, PolygonPart
from parcel_intel.domain.indicio_pieces import indicio_pieces
from parcel_intel.domain.indicio_stretches import line_between
from parcel_intel.domain.piece_withdrawal import (
    INFRASTRUCTURE_MIN_RUN_M,
    IndicioWithdrawal,
    InfrastructureCrossing,
    PieceWithdrawal,
    indicio_kept,
    measured_selection,
    piece_withdrawal,
    remaining_shape,
    remaining_stretches,
    resolve_crossings,
    withdrawal_notes,
    withdrawal_sources,
)
from parcel_intel.domain.planning_polygon import PlanningCategory
from parcel_intel.domain.planning_stretch import (
    INFRASTRUCTURE_CROSSING_NOTE,
    PLANNING_SUM_TOLERANCE_M,
    MunicipalPlanningStretchReport,
    PlanningContextCategory,
    PlanningCoverInconsistentError,
    PlanningLayerPolygon,
    PlanningLayerSnapshot,
    is_infrastructure_polygon,
    planning_zones,
    stretch_planning,
)
from tests.acceptance import test_historia_415 as h415
from tests.acceptance.test_historia_416 import (
    SIN_EJE,
    SOLAPE,
    UN_TROZO,
    _entry,
    _features,
    _km_m,
    _of,
    _publish,
    _record,
    _sidecar,
    _signals,
    _synthetic_entry,
)
from tests.acceptance.test_historia_459 import (  # noqa: F401  (fixtures de módulo)
    INE,
    _load,
    _snapshot,
    pipeline,
    published,
)
from tests.cut_signal_support import ReportSource, base_record, line, rect, report_of
from tests.fixtures.planeamiento_trozos import escenario as esc
from tests.fixtures.planeamiento_trozos.escenario import IDEM
from tests.km_support import k0, pairs
from tests.site.paginas import problemas_validacion

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
C = PlanningContextCategory
INFRA = "Suelo No Urbanizable Protegido. Infraestructuras"
NOTE_TEXT = INFRASTRUCTURE_CROSSING_NOTE.encode("utf-8")

Crossings = Mapping[tuple[str, int], tuple[tuple[float, float], ...]]


# --- Utilidades -----------------------------------------------------------------------------


def _infra_signals(
    pipeline: dict[str, Path],  # noqa: F811
    dest: Path,
    crossings: Crossings,
    changes: list[tuple[str, int, str]] | None = None,
) -> Path:
    """Señales sintéticas de #416 (`changes`) y, en el fichero de planeamiento por trozo, los
    trozos de `crossings` (prefijo, trozo) → intervalos a lo largo del trozo, todo el trozo
    `no_urbanizable`."""
    signals = _signals(pipeline, dest, changes or [])
    path = signals / "planeamiento_trozos" / f"{INE}.json"
    document = _load(path)
    for piece in document["trozos"]:
        for (prefix, k), intervals in crossings.items():
            if piece["indicio"].startswith(prefix) and piece["trozo"] == k:
                piece["metros"] = {
                    **{key: 0.0 for key in piece["metros"]},
                    "no_urbanizable": piece["longitud_m"],
                }
                piece["predominante"] = "no_urbanizable"
                piece["infraestructura"] = [list(i) for i in intervals]
    path.write_text(json.dumps(document), encoding="utf-8")
    return signals


def _piece_lengths(pipeline: dict[str, Path], prefix: str) -> list[float]:  # noqa: F811
    internal = GeoJsonDiscrepancyReportReader(pipeline["interno"]).get_report(INE)
    [record] = [r for r in internal.records if r.record_id.startswith(prefix)]
    return [round(line_length(piece), 2) for piece in indicio_pieces(record.discrepancy.zone)]


def _best_piece(pipeline: dict[str, Path], prefix: str) -> tuple[int, float]:  # noqa: F811
    """El trozo de un indicio con eje cuya ventana de km es más larga, y su longitud."""
    entry = _entry(pipeline, prefix)
    lengths = _piece_lengths(pipeline, prefix)
    k = max(
        range(len(entry.pieces)),
        key=lambda i: sum(b - a for a, b in pairs(entry.pieces[i].km_intervals)),
    )
    return k, lengths[k]


def _middle(length: float, size: float) -> tuple[tuple[float, float], ...]:
    start = round(length / 2 - size / 2, 2)
    return ((start, round(start + size, 2)),)


def _w(
    *pieces: PieceWithdrawal, crossings: tuple[InfrastructureCrossing, ...] = ()
) -> IndicioWithdrawal:
    return IndicioWithdrawal("a" * 16, tuple(pieces), crossings)


def _piece(
    k: int, length: float = 1000.0, along: tuple[tuple[float, float], ...] = (), reason: Any = None
) -> PieceWithdrawal:
    return PieceWithdrawal(k, length, reason, False, False, along)


@pytest.fixture(scope="module")
def crossed(pipeline: dict[str, Path], tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:  # noqa: F811
    """Publicación con un cruce de 40 m en el centro del trozo de SOLAPE con más km, otro de
    40 m en el trozo 0 de SIN_EJE (sin eje) y nada más."""
    base = tmp_path_factory.mktemp("h706")
    k, length = _best_piece(pipeline, SOLAPE)
    sin_eje = _piece_lengths(pipeline, SIN_EJE)
    crossings = {(SOLAPE, k): _middle(length, 40.0), (SIN_EJE, 0): _middle(sin_eje[0], 40.0)}
    signals = _infra_signals(pipeline, base / "senales", crossings)
    before = {
        name: _snapshot(path)
        for name, path in (
            ("interno", pipeline["interno"]),
            ("tramos", pipeline["tramos"]),
            ("senales", signals),
        )
    }
    code, out, err = _publish(pipeline, base / "site", signals)
    assert code == 0, err
    return {
        "site": base / "site",
        "out": out,
        "err": err,
        "before": before,
        "signals": signals,
        "piece": k,
        "crossings": crossings,
    }


# --- Criterios ------------------------------------------------------------------------------


def test_ca1_solo_la_clase_de_la_lista_cerrada() -> None:
    """CA1. Dado un polígono de planeamiento con `clasificacion_detalle` exactamente «Suelo No Urbanizable Protegido. Infraestructuras» (normalizado) y otro con «Sistema General de Infraestructura E.D.A.R» o con la palabra «infraestructura» en otro texto, cuando se mide un trozo que los cruza, entonces solo el primero cuenta como suelo de infraestructuras."""
    nu = PlanningCategory.NO_URBANIZABLE
    general = "Suelo No Urbanizable Protegido"

    def polygon(
        record_id: str, detail: str, x0: float, x1: float, general: str = general
    ) -> PlanningLayerPolygon:
        return PlanningLayerPolygon(
            record_id, nu, general, detail, (PolygonPart(rect(x0, -10, x1, 10).rings[0]),)
        )

    polygons = [
        polygon("a", "suelo no urbanizable  protegido. INFRAESTRUCTURAS", 100, 150),
        polygon("b", "Sistema General de Infraestructura E.D.A.R", 200, 250),
        polygon("c", "Infraestructura viaria", 300, 350),
        polygon(
            "d",
            "",
            400,
            450,
            general="Suelo No Urbanizable Protegido. Infraestructuras de transporte",
        ),
    ]
    assert [is_infrastructure_polygon(p) for p in polygons] == [True, False, False, False]
    zones = planning_zones(polygons)
    selected = frozenset(i for i, z in enumerate(zones) if z.infrastructure)
    [found] = ShapelyLineZoneIntervals().intervals_inside(
        [line((0, 0), (500, 0)).lines[0]], [z.parts for z in zones], selected
    )
    assert [(round(a, 6), round(b, 6)) for a, b in found] == [(100.0, 150.0)]


def test_ca2_publicado_sin_el_intervalo_del_cruce(
    pipeline: dict[str, Path],  # noqa: F811
    published: Any,  # noqa: F811
    crossed: dict[str, Any],
) -> None:
    """CA2. Dado un trozo con un cruce de 25 m o más seguidos dentro del suelo de infraestructuras, cuando se ejecuta `publicar-discrepancias`, entonces el indicio publicado no incluye ese intervalo (los tramos se parten con la lógica de CA10 a CA12 de #416: km, longitud, `muy_corto` e id recalculados, `ids_anteriores`) y conserva el resto del trozo."""
    entry = _entry(pipeline, SOLAPE)
    public = published["ids"][entry.record_id]
    before = _of(published["document"]["features"], public)
    after = _of(_features(crossed["site"]), public)
    total_before = sum(f["properties"]["tramo"]["longitud_m"] for f in before)
    total_after = sum(f["properties"]["tramo"]["longitud_m"] for f in after)
    # Se quitan unos 40 m (más el residuo, si lo hay) y se conserva el resto.
    assert 30 <= total_before - total_after <= 40 + 2 * 25 + 2, (total_before, total_after)
    assert len(after) == len(before) + 1
    changed = {f["id"] for f in after} - {f["id"] for f in before}
    assert changed
    old_ids = {f["id"] for f in before} - {f["id"] for f in after}
    for feature in after:
        tramo = feature["properties"]["tramo"]
        start, end = _km_m(feature)
        assert tramo["longitud_m"] == round(end - start)
        assert tramo["muy_corto"] == (tramo["longitud_m"] < 50)
        if feature["id"] in changed:
            assert old_ids & set(feature["properties"]["ids_anteriores"])
    # El hueco entre las dos partes nuevas está dentro de la ventana del trozo cruzado.
    window = pairs(entry.pieces[crossed["piece"]].km_intervals)
    parts = sorted(_km_m(f) for f in after if f["id"] in changed)
    gaps = [(a[1], b[0]) for a, b in zip(parts, parts[1:], strict=False) if b[0] - a[1] > 1]
    assert gaps and any(w0 - 1 <= g0 and g1 <= w1 + 1 for g0, g1 in gaps for w0, w1 in window)
    assert ": retirada:" in crossed["out"] and "infraestructura: 2 cruces" in crossed["out"]


def test_ca3_cruce_de_menos_de_25_m_no_retira(
    pipeline: dict[str, Path],  # noqa: F811
    published: Any,  # noqa: F811
    tmp_path: Path,
) -> None:
    """CA3. Dado un cruce de menos de 25 m, entonces no se retira nada."""
    k, length = _best_piece(pipeline, SOLAPE)
    signals = _infra_signals(pipeline, tmp_path / "senales", {(SOLAPE, k): _middle(length, 24.9)})
    code, out, err = _publish(pipeline, tmp_path / "site", signals)
    assert code == 0, err
    assert _features(tmp_path / "site") == published["document"]["features"]
    assert "infraestructura: 0 cruces, 0 m, 0 sin proyección" in out
    # El umbral es inclusivo: 25 m justos sí cuentan.
    withdrawal = _w(_piece(0, 100.0, ((10.0, 35.0),)))
    zone = MultiLineGeometry((((0.0, 0.0), (100.0, 0.0)),), 25830)
    entry = replace(_synthetic_entry(), stretches=(), pieces=())
    assert (
        resolve_crossings(withdrawal, entry, zone).crossings[0].length_m == INFRASTRUCTURE_MIN_RUN_M
    )
    short = _w(_piece(0, 100.0, ((10.0, 34.99),)))
    assert resolve_crossings(short, entry, zone) is short


def test_ca4_lo_que_retira_416_no_cuenta_otra_vez() -> None:
    """CA4. Dado un intervalo que ya retira #416 (zona edificada o urbano o urbanizable), entonces no se cuenta otra vez como infraestructura. El resumen cuenta los metros y los intervalos retirados por infraestructura aparte, sin ids de Catastro."""
    record = "a" * 16
    built = StretchBuiltZone(record, 0, BuiltZoneAssessment("si", 200.0, 150.0, None))
    planning = stretch_planning(record, 0, 200.0, {C.NO_URBANIZABLE: 200.0}, [(10.0, 60.0)])
    assert piece_withdrawal(built, planning).infrastructure_inside == ()  # lo retira #416
    free = replace(built, assessment=BuiltZoneAssessment("no", 200.0, 0.0, None))
    assert piece_withdrawal(free, planning).infrastructure_inside == ((10.0, 60.0),)
    # Con eje: trozo 0 en [0, 500] con dos cruces; el trozo 1 [400, 600] lo retira #416.
    entry = _synthetic_entry()
    entry = replace(
        entry,
        pieces=(
            replace(
                entry.pieces[0],
                km_intervals=k0(
                    (0.0, 500.0),
                ),
            ),
            entry.pieces[1],
            entry.pieces[2],
        ),
    )
    crossings = (
        InfrastructureCrossing(0, ((100.0, 150.0),), 50.0, k0((100.0, 150.0))),
        InfrastructureCrossing(0, ((450.0, 500.0),), 50.0, k0((450.0, 500.0))),
    )
    withdrawal = _w(_piece(0), _piece(1, reason="suelo_urbano"), _piece(2), crossings=crossings)
    notes = withdrawal_notes({entry.record_id: withdrawal}, {entry.record_id: entry}, _sources())
    assert (notes.infrastructure_crossings, notes.infrastructure_metres) == (1, 50)
    assert dict(notes.pieces_by_reason)["suelo_urbano"] == 1
    count = withdrawal_sidecar(notes)["recuento"]
    assert isinstance(count, dict)
    assert count["cruces_infraestructura"] == 1 and count["metros_infraestructura"] == 50
    assert record not in json.dumps(withdrawal_sidecar(notes))


def _sources() -> Any:
    from tests.indicio_publication_support import no_withdrawal_signal_reports

    internal = esc.scenario_report()
    built, planning = no_withdrawal_signal_reports(internal, "c" * 64)
    return withdrawal_sources(built, planning)


def test_ca5_sin_cruce_byte_a_byte_y_todo_retirado(
    pipeline: dict[str, Path],  # noqa: F811
    published: Any,  # noqa: F811
    crossed: dict[str, Any],
) -> None:
    """CA5. Dado un indicio sin ningún cruce, entonces su feature o sus tramos salen byte a byte iguales que sin esta historia. Dado un indicio cuyos trozos se retiran todos, se aplica CA3 de #416 (sin feature; colección vacía con `.procedencia.json` si es todo el municipio)."""
    touched = {published["ids"][_record(pipeline, p)] for p in (SOLAPE, SIN_EJE)}
    before = {
        f["id"]: json.dumps(f, sort_keys=True)
        for f in published["document"]["features"]
        if f["properties"]["indicio"] not in touched
    }
    after = {
        f["id"]: json.dumps(f, sort_keys=True)
        for f in _features(crossed["site"])
        if f["properties"]["indicio"] not in touched
    }
    assert before and after == before
    assert _of(_features(crossed["site"]), published["ids"][_record(pipeline, UN_TROZO)])
    # Todo el trozo en el cruce: sin eje no queda nada; con eje, ningún tramo.
    zone = MultiLineGeometry((((0.0, 0.0), (100.0, 0.0)),), 25830)
    no_axis = replace(_synthetic_entry(), stretches=(), pieces=())
    gone = resolve_crossings(_w(_piece(0, 100.0, ((0.0, 100.0),))), no_axis, zone)
    assert remaining_shape(zone, gone) is None and not indicio_kept(no_axis, gone)
    entry = _synthetic_entry()
    every = _w(
        *(_piece(k) for k in range(3)),
        crossings=tuple(
            InfrastructureCrossing(k, ((0.0, 1.0),), 400.0, p.km_intervals)
            for k, p in enumerate(entry.pieces)
        ),
    )
    assert remaining_stretches(entry, every) == () and not indicio_kept(entry, every)


def test_ca6_fichero_interno_con_intervalos_y_reglas(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    pipeline: dict[str, Path],  # noqa: F811
    crossed: dict[str, Any],
) -> None:
    """CA6. (Reescrito por el arquitecto, 2026-12-09: la ficha del backoffice pasa a #737.) Dado el fichero INTERNO de `planeamiento-trozos`, entonces cada trozo calculado lleva sus intervalos dentro del suelo de infraestructuras (`infraestructura`: metros desde/hasta a lo largo del trozo) y el bloque `reglas.infraestructura` lleva la lista cerrada de clases y la nota «Cruce con infraestructura prevista en el planeamiento (suelo de infraestructuras): revisar si hay paso habilitado»; el informe interno de discrepancias conserva el indicio completo. Ni `discrepancias`, ni `zona-edificada`, ni `tramos-indicio` cambian sus ficheros. Nada de esto llega a `site/`."""
    esc.write_reports(tmp_path)
    polygons = (
        *esc.POLYGONS,
        ("nu-infra", "Suelo No Urbanizable Protegido", INFRA, (1000, 450, 1040, 550)),
        (
            "edar",
            "Suelo No Urbanizable Protegido",
            "Sistema General de Infraestructura E.D.A.R",
            (1100, 450, 1140, 550),
        ),
    )
    esc.write_layer(tmp_path / "capa", esc.planning_layer(polygons))
    code, out, err = h415.run_cli(capsys, h415.cli_args(tmp_path))
    assert code == 0, err
    data = h415.output(tmp_path)
    assert data["metodo"] == "planeamiento_trozo@2"
    rules = data["reglas"]["infraestructura"]
    assert rules["clases"] == [INFRA]
    assert rules["nota"] == (
        "Cruce con infraestructura prevista en el planeamiento (suelo de infraestructuras): revisar si hay paso habilitado"
    )
    crossing = h415.stretch(data, esc.I1, 1)  # el trozo de (1000, 500) a (4100, 500)
    assert crossing["infraestructura"] == [[0.0, 40.0]]
    assert crossing["metros"]["no_urbanizable"] >= 40.0  # sigue siendo no_urbanizable
    others = [t for t in data["trozos"] if (t["indicio"], t["trozo"]) != (esc.I1, 1)]
    assert all(t["infraestructura"] == [] for t in others if t["planeamiento"] == "calculado")
    assert data["capa_planeamiento"]["poligonos_infraestructura"] == 1
    assert "infraestructura: 1 trozos con cruce, 40 m" in out
    # El informe interno conserva el indicio completo y los ficheros de las otras señales no
    # cambian; nada de la señal llega a site/.
    assert _snapshot(pipeline["interno"]) == crossed["before"]["interno"]
    assert _snapshot(pipeline["tramos"]) == crossed["before"]["tramos"]
    assert _snapshot(crossed["signals"]) == crossed["before"]["senales"]
    internal = GeoJsonDiscrepancyReportReader(pipeline["interno"]).get_report(INE)
    assert any(r.record_id.startswith(SOLAPE) for r in internal.records)
    for content in _snapshot(crossed["site"]).values():
        assert NOTE_TEXT not in content
        assert b'"infraestructura": [' not in content
    site = ROOT / "site"
    for path in site.rglob("*"):
        if path.is_file() and path.suffix in (".json", ".geojson", ".html", ".js"):
            assert NOTE_TEXT not in path.read_bytes(), path


def test_ca7_bloque_retirada_con_la_regla_de_infraestructura(crossed: dict[str, Any]) -> None:
    """CA7. Dado el `.procedencia.json`, entonces el bloque `retirada` añade la regla de infraestructura, su lista cerrada de clases, el umbral con la nota «valores iniciales no validados» y los recuentos. Ninguna geometría de la zona de planeamiento sale en `site/`."""
    block = _sidecar(crossed["site"])["retirada"]
    assert set(block) == set(WITHDRAWAL_SIDECAR_KEYS)
    assert set(block["recuento"]) == set(WITHDRAWAL_COUNT_KEYS)
    assert block["metodo"] == "retirada_trozos@4"
    rule = block["infraestructura"]
    assert rule["clases_planeamiento"] == [INFRA]
    assert rule["categoria"] == "no_urbanizable"
    assert "infraestructuras" in rule["regla"]
    assert "infraestructuras" in block["politica"]
    assert block["umbrales"]["infraestructura_longitud_minima_m"] == 25.0
    assert block["umbrales"]["nota"] == "valores iniciales no validados"
    count = block["recuento"]
    assert count["cruces_infraestructura"] == 2
    assert 70 <= count["metros_infraestructura"] <= 90
    assert count["cruces_infraestructura_sin_proyeccion"] == 0
    assert block["metodos_senales"]["planeamiento"] == "planeamiento_trozo@2"
    text = json.dumps(block)
    assert "Cruce con infraestructura" not in text and "coordinates" not in text


@pytest.mark.integration
def test_ca8_recuento_con_datos_reales() -> None:
    """CA8. [integración, pendiente-local] Con los datos reales, recuento antes y después por municipio de indicios, metros e intervalos retirados por infraestructura, hecho en local y con `nice`; se espera efecto solo en 28052 y ninguno en el resto. Las cifras van en `REGISTRY.md`, agregadas y sin ids."""
    registry = (ROOT / "src" / "parcel_intel" / "sources" / "REGISTRY.md").read_text(
        encoding="utf-8"
    )
    assert "Cruces con suelo de infraestructuras (#706" in registry
    block = registry.split("Cruces con suelo de infraestructuras (#706", 1)[1][:3000]
    assert "28052" in block


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("sin_fichero", "sin fichero de planeamiento por trozo; ejecuta planeamiento-trozos"),
        (
            "sin_senal",
            "fichero de planeamiento por trozo no válido; vuelve a ejecutar planeamiento-trozos",
        ),
        ("metodo_1", "fichero de planeamiento por trozo de otro método"),
        ("municipio", "el fichero de planeamiento por trozo no corresponde al informe"),
        ("longitud", "el fichero de planeamiento por trozo no corresponde al informe"),
        ("sha", "la capa de planeamiento ha cambiado desde planeamiento-trozos"),
    ],
)
def test_ca9_fichero_de_planeamiento_todo_o_nada(
    pipeline: dict[str, Path],  # noqa: F811
    tmp_path: Path,
    case: str,
    expected: str,
) -> None:
    """CA9. Dado el fichero de planeamiento por trozo, o su señal de infraestructura, ausente, de otro método, de otro municipio, con otra longitud (a 0,01 m) o con un sha256 de capa distinto del de hoy, entonces el municipio falla todo o nada con un motivo fijo sin ids que manda a `planeamiento-trozos` (misma lógica que CA14 de #416)."""
    signals = _infra_signals(pipeline, tmp_path / "senales", {})
    path = signals / "planeamiento_trozos" / f"{INE}.json"
    document = _load(path)
    first = _record(pipeline, SOLAPE)
    if case == "sin_fichero":
        path.unlink()
    else:
        if case == "sin_senal":
            for piece in document["trozos"]:
                piece.pop("infraestructura")
        elif case == "metodo_1":
            document["metodo"] = "planeamiento_trozo@1"
            del document["reglas"]["infraestructura"]
            for piece in document["trozos"]:
                piece.pop("infraestructura")
        elif case == "municipio":
            document["municipio"] = "28045"
        elif case == "longitud":
            piece = next(t for t in document["trozos"] if t["indicio"] == first)
            piece["longitud_m"] -= 0.02
        elif case == "sha":
            document["capa_planeamiento"].update(sha256="f" * 64)
        path.write_text(json.dumps(document), encoding="utf-8")
    site = tmp_path / "site"
    code, _, err = _publish(pipeline, site, signals)
    assert code == 1
    assert f"ERROR {INE}: retirada de trozos: " in err
    assert expected in err and "planeamiento-trozos" in err
    assert first not in err and "ti-" not in err
    assert _snapshot(site) == {}


def test_ca10_viñeta_en_metodologia_y_marca() -> None:
    """CA10. (Fundador, 2026-12-08, comentario de esta issue.) La PR añade la viñeta de «Qué no señalamos» de `site/metodologia/` con el texto aprobado en https://github.com/murcialito/paso-comun/issues/703#issuecomment-7529207684 («Los cruces con autovías, ferrocarriles y otras infraestructuras previstas en el planeamiento. Los seguimos revisando de forma interna, por si falta un paso.», sin el rótulo «(con #706)»), y renueva la marca de `metodologia` en `curated/paginas/validaciones.json`. La fusiona el fundador (toca `curated/`)."""
    html = (ROOT / "site" / "metodologia" / "index.html").read_text(encoding="utf-8")
    section = html.split("Qué no señalamos", 1)[1].split("</ul>", 1)[0]
    assert (
        "<li>Los cruces con autovías, ferrocarriles y otras infraestructuras previstas en el"
        " planeamiento. Los seguimos revisando de forma interna, por si falta un paso.</li>"
    ) in section
    assert "#706" not in section
    marks = json.loads(
        (ROOT / "curated" / "paginas" / "validaciones.json").read_text(encoding="utf-8")
    )
    mark = marks["paginas"]["metodologia"]
    # #819 renovó la marca de la página entera con la aprobación del párrafo del SOLAPE, y #1076
    # con la de las viñetas del cruce y del desplazamiento corto (criterio @5).
    assert mark["comentario"].endswith(
        (
            "/issues/703#issuecomment-7529207684",
            "/issues/819#issuecomment-7783163821",
            "/issues/1076#issuecomment-8146045976",
        )
    )
    assert mark["fecha"] >= "2026-12-09"
    assert (
        problemas_validacion(ROOT / "site", ROOT / "curated" / "paginas" / "validaciones.json")
        == []
    )


def _assess(*polygons: PlanningLayerPolygon) -> MunicipalPlanningStretchReport:
    class Layers:
        def read(self, municipality_code: str) -> PlanningLayerSnapshot:
            return PlanningLayerSnapshot("28043", polygons, IDEM, "a" * 64)

    class Sink:
        def write(self, report: MunicipalPlanningStretchReport) -> None:
            pass

    report = report_of(base_record("1" * 16, line((0.0, 0.0), (300.0, 0.0))))
    result = AssessPlanningStretchesUseCase(
        ReportSource(report),
        Layers(),
        ShapelyLineZoneCover(),
        ShapelyLineZoneIntervals(),
        Sink(),
    ).execute("28043")
    assert result is not None
    return result


def test_ca11_menor_area_primero_y_suma_acotada() -> None:
    """CA11. Dado un polígono de infraestructuras solapado por otro más pequeño de suelo urbano, cuando se mide un trozo que cruza el solape, entonces lo solapado cuenta como suelo urbano y no como infraestructura («menor área primero», ADR 0096 §3). Los metros de las 7 categorías y la predominante salen iguales que con `planeamiento_trozo@1` para las mismas entradas; la suma de los intervalos de infraestructura nunca supera los metros `no_urbanizable` del trozo más 0,05 m (si no, `PlanningCoverInconsistentError` y el municipio falla)."""

    def parts(x0: float, x1: float, h: float) -> tuple[PolygonPart, ...]:
        return (PolygonPart(rect(x0, -h, x1, h).rings[0]),)

    nu = PlanningCategory.NO_URBANIZABLE
    infra = PlanningLayerPolygon(
        "infra", nu, "Suelo No Urbanizable Protegido", INFRA, parts(100, 200, 50)
    )
    urban = PlanningLayerPolygon(
        "urb", PlanningCategory.URBANO, "Suelo Urbano", "", parts(140, 160, 20)
    )
    big = PlanningLayerPolygon("nu", nu, "Suelo No Urbanizable Común", "", parts(-10, 400, 400))
    [item] = _assess(infra, urban, big).stretches
    assert [(round(a, 2), round(b, 2)) for a, b in item.infrastructure] == [
        (100.0, 140.0),
        (160.0, 200.0),
    ]
    assert item.metres_of(C.SUELO_URBANO) == pytest.approx(20.0)
    # Como con @1: el mismo polígono sin la clase de la lista da los mismos metros.
    plain = replace(infra, detailed_classification="Suelo No Urbanizable Protegido")
    [before] = _assess(plain, urban, big).stretches
    assert before.metres == item.metres and before.predominant == item.predominant
    assert before.infrastructure == ()
    total = math.fsum(b - a for a, b in item.infrastructure)
    assert total <= item.metres_of(C.NO_URBANIZABLE) + PLANNING_SUM_TOLERANCE_M
    with pytest.raises(PlanningCoverInconsistentError):
        stretch_planning("1" * 16, 0, 300.0, {C.NO_URBANIZABLE: 50.0}, [(0.0, 60.0)])


def test_ca12_cruce_por_el_arranque_del_anillo() -> None:
    """CA12. Dado un indicio de franja (zona `Geometry`, trozos en anillo) con un cruce que pasa por el arranque del anillo (15 m al final y 15 m al principio del trozo), entonces cuenta como un cruce de 30 m y se retira. El mismo reparto en un indicio de línea (`LineGeometry`) son dos cruces de 15 m y no se retira nada."""
    along = ((0.0, 15.0), (185.0, 200.0))
    withdrawal = _w(_piece(0, 200.0, along))
    no_axis = replace(_synthetic_entry(), stretches=(), pieces=())
    strip = Geometry(
        rings=(((0.0, 0.0), (100.0, 0.0), (100.0, 10.0), (0.0, 10.0), (0.0, 0.0)),), srid=25830
    )
    [crossing] = resolve_crossings(withdrawal, no_axis, strip).crossings
    assert crossing.length_m == 30.0 and crossing.along == along
    lines = MultiLineGeometry((((0.0, 0.0), (200.0, 0.0)),), 25830)
    assert resolve_crossings(withdrawal, no_axis, lines) is withdrawal


def test_ca13_cruce_sin_km_no_se_retira_y_se_cuenta() -> None:
    """CA13. Dado un indicio con eje cuyo trozo con un cruce de 25 m o más no tiene intervalos de km (`fuera_del_eje` u otro motivo de #729), o cuyo cruce no proyecta sobre sus tramos, entonces no se retira nada por ese cruce y el bloque `retirada` lo cuenta en `cruces_infraestructura_sin_proyeccion`."""
    entry = _synthetic_entry()
    off_axis = replace(
        entry,
        pieces=(
            replace(entry.pieces[0], km_intervals=(), reason="fuera_del_eje", stretch_id=None),
            replace(
                entry.pieces[1],
                km_intervals=k0(
                    (2000.0, 2100.0),
                ),
            ),  # no proyecta
            entry.pieces[2],
        ),
    )
    zone = MultiLineGeometry(
        (((0.0, 0.0), (400.0, 0.0)), ((400.0, 0.0), (600.0, 0.0)), ((600.0, 0.0), (1000.0, 0.0))),
        25830,
    )
    withdrawal = _w(
        _piece(0, 400.0, ((100.0, 150.0),)), _piece(1, 200.0, ((50.0, 100.0),)), _piece(2, 400.0)
    )
    resolved = resolve_crossings(withdrawal, off_axis, zone)
    assert resolved.crossings == () and resolved.crossings_unmapped == 2
    assert remaining_stretches(off_axis, resolved)[0].stretch is off_axis.stretches[0]
    notes = withdrawal_notes({entry.record_id: resolved}, {entry.record_id: off_axis}, _sources())
    count = withdrawal_sidecar(notes)["recuento"]
    assert isinstance(count, dict)
    assert count["cruces_infraestructura_sin_proyeccion"] == 2
    assert count["cruces_infraestructura"] == 0


def test_ca14_sin_eje_multilinea_partida(
    pipeline: dict[str, Path],  # noqa: F811
    published: Any,  # noqa: F811
    crossed: dict[str, Any],
) -> None:
    """CA14. Dado un indicio sin eje con un cruce, entonces su geometría publicada es la MultiLineString de los trozos que quedan, con el trozo del cruce partido (`line_between`) y sin las partes de menos de 25 m que tocan el cruce (residuo de #416); la tabla de convergencia mide esa misma geometría."""
    piece_0 = ((0.0, 0.0), (200.0, 0.0))
    piece_1 = ((0.0, 50.0), (300.0, 50.0))
    zone = MultiLineGeometry((piece_0, piece_1), 25830)
    no_axis = replace(_synthetic_entry(), stretches=(), pieces=())
    resolved = resolve_crossings(
        _w(_piece(0, 200.0, ((80.0, 120.0),)), _piece(1, 300.0, ((10.0, 50.0),))), no_axis, zone
    )
    shape = remaining_shape(zone, resolved)
    assert isinstance(shape, MultiLineGeometry)
    assert shape.lines == (
        line_between(piece_0, 0.0, 80.0),
        line_between(piece_0, 120.0, 200.0),
        line_between(piece_1, 50.0, 300.0),  # la parte de 10 m que toca el cruce no sale
    )
    assert measured_selection(zone, resolved) == shape
    # Por la CLI: el trozo 0 de SIN_EJE sale partido en dos.
    public = published["ids"][_record(pipeline, SIN_EJE)]
    [feature] = _of(_features(crossed["site"]), public)
    [before] = _of(published["document"]["features"], public)
    assert feature["geometry"]["type"] == "MultiLineString"
    count_before = (
        len(before["geometry"]["coordinates"])
        if before["geometry"]["type"] == "MultiLineString"
        else 3
    )
    assert len(feature["geometry"]["coordinates"]) == count_before + 1

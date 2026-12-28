"""Historia #542: un indicio de vía pecuaria no sale si una carretera asfaltada ya recorre su
franja por dentro (criterio `discrepancia_trazados@2`, ADR 0102). Los docstrings copian el
criterio literal.

Ajustes, todos explicados también en la PR:

- **Decisión del fundador (2026-12-02, comentario en la issue), posterior al diseño: solo
  carreteras.** Solo una carretera ASFALTADA de la red del IGN (`camino_asfaltado`, ADR 0050;
  `ComparableTrail.paved_road`) cubre una franja por dentro. Un camino de tierra (`camino_actual`)
  y Catastro `VT` no la cubren (`STRIP_COVER_COUNTERPARTS = {"ign_red_transporte"}` con
  `paved_road`). Por eso, donde CA1, CA3 y CA4 dicen «camino actual o asfaltado», se prueba con la
  carretera asfaltada y, además, que el mismo camino sin asfaltar NO cubre; y en CA4 el caso «sur
  de Aranjuez» (camino de tierra) **sigue saliendo** con @2 y se cuenta aparte en
  `camino_sin_asfaltar_en_franja`, como pide el fundador.
- **CA4, geometría del Tajo**: con el ensanche de 70 m del diseño, las piezas altas de los bordes
  oblicuos no tienen sección (el rayo cruza el ensanche en diagonal, más de 150 m) y quedan 14 m
  sin cubrir: el `SOLAPE` encoge pero no desaparece. Como manda el diseño, se corrige la geometría
  (ensanche de 50 m; ver `tests/fixtures/historia_542/sintetico.py`) y el de 70 m es el caso
  «`SOLAPE` que encoge» de CA7.
- **CA7, «`AUSENTE_EN_FUENTE` que pasa a ninguno» y «`DESPLAZAMIENTO` de Catastro → IGN que pasa
  a ninguno»**: con el criterio del diseño no se pueden construir. Los dos tipos exigen que con @1
  ninguna muestra esté cubierta, y los pseudo-ejes de las cabeceras (y de las puntas) cruzan la
  franja de borde a borde, así que una carretera que llega a los extremos pasa a menos de la
  tolerancia de alguno (y entonces @1 ya da `SOLAPE`), y una que no llega deja sin cubrir las
  cabeceras, cuyas piezas además no tienen sección si la franja mide más de 150 m. Se prueba que
  los dos pasan a `SOLAPE` con lo no cubierto solo en los extremos, y se escala al fundador.
"""

# ruff: noqa: E501
# Los docstrings copian el criterio literal y pasan de 100 columnas (lección de #284).

import contextlib
import dataclasses
import inspect
import io
import json
import time
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.discrepancy_files.geojson_reader import read_report
from parcel_intel.cli import main
from parcel_intel.domain import discrepancy_detection as detection
from parcel_intel.domain.discrepancy import (
    ComparableTrail,
    Discrepancy,
    NonMetricCrsError,
    SourceRef,
    TrailComparison,
    TrailRef,
    compare_trail,
    compare_trail_versions,
)
from parcel_intel.domain.discrepancy_criterion import (
    ANCESTOR_CRITERIA,
    STRIP_COVER_MIN_ALIGNED_M,
    strip_border_margin_m,
)
from parcel_intel.domain.discrepancy_detection import criterion_label, previous_criterion_label
from parcel_intel.domain.discrepancy_report import MunicipalDiscrepancyReport
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry, Point
from parcel_intel.domain.municipality import HITO_MUNICIPALITY_CODES
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.published_discrepancy import (
    PREDECESSOR_SHARED,
    build_discrepancy_layer,
)
from parcel_intel.domain.published_stretches import StretchNotPublishableError
from parcel_intel.domain.trail import SourceKind
from tests.convergence_support import indicio_images, indicio_tables, no_axis_stretches
from tests.fixtures.historia_542 import sintetico as fx
from tests.fixtures.historia_542.criterio_v1 import compare_trail_v1

pytestmark = pytest.mark.acceptance

# Desde #1033 (ADR 0176) el criterio actual es @5: @2, el de esta historia, es `ancestors[1]` y
# @1 es `ancestors[2]` (desde #846, `ancestors[0]` y `ancestors[1]`; desde #703, `previous` y
# `ancestors[0]`). Aquí `CRITERION` es @2 y `PREVIOUS_CRITERION` es @1, y
# `_compare`/`_layer_comparison` devuelven la vista @2 frente a @1 (`_v2_view`). Los tests que
# pasan por la CLI ven el informe @5.
CRITERION, PREVIOUS_CRITERION = ANCESTOR_CRITERIA[1:]

ROOT = Path(__file__).resolve().parents[2]
DERIVED = ROOT / "data" / "derived"
# Los 7 municipios del piloto, de la constante del dominio (los códigos escritos a mano tenían
# 28140 y 28132 en lugar de Belmonte 28019 y Valdelaguna 28157, y CA8 se saltaba siempre).
AMBITO = HITO_MUNICIPALITY_CODES


# --- Ayudantes ---------------------------------------------------------------------------


def _source(kind: SourceKind) -> SourceRef:
    return SourceRef(
        kind,
        Provenance(
            "SINTÉTICO",
            "https://example.invalid/542",
            date(2026, 12, 2),
            "SINTÉTICA",
            Redistribution.PUBLIC,
        ),
        None,
    )


VIA = _source("via_pecuaria_oficial")
IGN = _source("ign_red_transporte")
CAT = _source("catastro_vt")


def _rect(x0: float, y0: float, x1: float, y1: float) -> tuple[Point, ...]:
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))


def _strip(*rings: tuple[Point, ...]) -> Geometry:
    return Geometry(rings=rings, srid=25830)


def _lines(*parts: Sequence[Point]) -> MultiLineGeometry:
    return MultiLineGeometry(lines=tuple(tuple(part) for part in parts), srid=25830)


def _compare(
    subject: Geometry,
    road: MultiLineGeometry,
    *,
    paved: bool = True,
    a: SourceRef = VIA,
    b: SourceRef = IGN,
) -> TrailComparison:
    counterpart = ComparableTrail(TrailRef("R", b), road, paved_road=paved)
    return _v2_view(
        compare_trail_versions(ComparableTrail(TrailRef("S", a), subject), b, [counterpart])
    )


def _v2_view(comparison: TrailComparison) -> TrailComparison:
    """@2 (el criterio de #542) como `current` y @1 como `previous` (ver arriba)."""
    return TrailComparison(
        current=comparison.ancestors[1] if comparison.ancestors else None,
        previous=comparison.ancestors[2] if comparison.ancestors else None,
        unpaved_strip_m=comparison.unpaved_strip_m,
    )


def _metres(discrepancy: Discrepancy | None) -> float:
    return 0.0 if discrepancy is None else detection.indicio_metres(discrepancy)


def _as_current(previous: Discrepancy | None) -> Discrepancy | None:
    """El resultado @1 con la etiqueta del criterio actual («todo salvo `criterion`»)."""
    if previous is None:
        return None
    return dataclasses.replace(previous, criterion=CRITERION)


def _uncovered_ys(discrepancy: Discrepancy) -> set[float]:
    zone = discrepancy.zone
    assert isinstance(zone, MultiLineGeometry)
    return {round(y, 1) for line in zone.lines for _, y in line}


# Franja ancha (60 m) y larga (400 m): pseudo-eje a h = 24000 / 920 = 26,1 m de cada borde.
WIDE = _rect(0.0, -30.0, 400.0, 30.0)
# A 16 m del pseudo-eje de los bordes largos (fuera de 11,18 m) y a 13,9 m del de las
# cabeceras (x = 26,1 y 373,9): con @1 ninguna muestra cubierta.
ROAD_INSIDE = _lines(((40.0, 20.0), (360.0, 20.0)))


# --- CA1 -----------------------------------------------------------------------------------


def test_ca1_una_carretera_que_recorre_la_franja_por_dentro_la_cubre() -> None:
    """CA1. Dado un sujeto de vía pecuaria (franja) y una contraparte de camino actual o asfaltado que **recorre la franja por dentro** (definición del Diseño, §1), cuando se compara, entonces ese tramo cuenta como cubierto aunque la contraparte esté más lejos del pseudo-eje que `tolerancia_par_m`. También con un sujeto de varias partes (dos anillos exteriores), con un anillo interior (hueco) y con una contraparte multilínea de varias partes (lección de la historia 0014 sobre geometría hecha a mano).

    Con la decisión del fundador, «camino actual o asfaltado» se prueba con la carretera
    asfaltada; el mismo trazado sin asfaltar no cubre nada."""
    single = _compare(_strip(WIDE), ROAD_INSIDE)
    assert single.previous is not None and single.current is not None
    # @1: la carretera está a 16 m del pseudo-eje, ninguna muestra cubierta.
    assert single.previous.kind == "DESPLAZAMIENTO"
    # @2: los bordes largos a la altura de la carretera (2 × 320 m, peso 0,5) quedan
    # cubiertos; el resto y las cabeceras (sin sección: el rayo recorre 400 m) no.
    assert single.current.kind == "SOLAPE"
    assert single.current.measurement("longitud_no_coincidente_m") == pytest.approx(140.0)
    assert single.current.measurement("longitud_cubierta_por_franja_m") == pytest.approx(320.0)
    assert single.current.measurement("margen_borde_m") == 5.0
    assert [ref.trail_id for ref in single.current.counterpart_trails] == ["R"]
    assert single.current.criterion == CRITERION

    # Sin asfaltar: no cubre (decisión del fundador); @2 = @1.
    dirt = _compare(_strip(WIDE), ROAD_INSIDE, paved=False)
    assert dirt.current == _as_current(dirt.previous)
    # Con @2 se contaban aparte los metros que un camino sin asfaltar recorre por dentro (CA8).
    # Desde #703 (@3) en una vía pecuaria esos metros ya cubren y no se cuentan aparte.
    raw = compare_trail_versions(
        ComparableTrail(TrailRef("S", VIA), _strip(WIDE)),
        IGN,
        [ComparableTrail(TrailRef("R", IGN), ROAD_INSIDE)],
    )
    assert raw.current is not None and raw.unpaved_strip_m == 0.0
    assert raw.current.measurement("longitud_cubierta_por_franja_m") == pytest.approx(320.0)

    # Dos anillos exteriores y una contraparte multilínea de dos partes, una por anillo.
    second = _rect(0.0, 1000.0, 400.0, 1060.0)
    two = _compare(
        _strip(WIDE, second),
        _lines(((40.0, 20.0), (360.0, 20.0)), ((40.0, 1050.0), (360.0, 1050.0))),
    )
    assert two.current is not None and two.previous is not None
    assert two.previous.kind == "DESPLAZAMIENTO"
    assert two.current.kind == "SOLAPE"
    assert two.current.measurement("longitud_cubierta_por_franja_m") == pytest.approx(640.0)
    assert two.current.measurement("longitud_no_coincidente_m") == pytest.approx(280.0)

    # Con un anillo interior (hueco) entre el borde sur y la carretera: los rayos del borde
    # sur que tropiezan con el hueco (x de 150 a 250) se quedan en él y no llegan a la
    # carretera; el borde norte sí la corta entero. Cubierto: 320 − 0,5 × 100 = 270 m. Las
    # secciones del propio hueco (antihorario, como el exterior) van hacia dentro del hueco:
    # límite anotado en el ADR 0102.
    hole = _rect(150.0, -20.0, 250.0, 5.0)
    holed = _compare(_strip(WIDE, hole), ROAD_INSIDE)
    assert holed.current is not None and holed.previous is not None
    assert holed.current.measurement("longitud_cubierta_por_franja_m") == pytest.approx(270.0)
    assert _metres(holed.current) == pytest.approx(315.0)
    assert _metres(holed.previous) == pytest.approx(585.0)


# --- CA2 -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("road", "paved"),
    [
        (_lines(((-10.0, 200.0), (410.0, 200.0))), True),  # lejos
        (_lines(((-10.0, 0.0), (180.0, 0.0))), True),  # por el centro, hasta la mitad: @1
        (ROAD_INSIDE, False),  # dentro, sin asfaltar
    ],
)
def test_ca2_sin_carretera_dentro_el_resultado_es_el_de_hoy(
    road: MultiLineGeometry, paved: bool
) -> None:
    """CA2. Dado un tramo de franja sin ningún camino ni carretera dentro (ni en el margen de borde), cuando se compara, entonces el resultado es el mismo que hoy (tipo, zona, confianza y evidencia; todo salvo `criterion`), y lo prueba un test de regresión que compara `current` con `previous` de `compare_trail_versions`."""
    comparison = _compare(_strip(WIDE), road, paved=paved)
    assert comparison.previous is not None
    assert comparison.previous.criterion == PREVIOUS_CRITERION
    assert comparison.current == _as_current(comparison.previous)


# --- CA3 -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "road",
    [
        _lines(((200.0, -100.0), (200.0, 100.0))),  # cruce a 90°
        _lines(((100.0, -100.0), (300.0, 100.0))),  # cruce a 45°
        _lines(((-10.0, 36.0), (410.0, 36.0))),  # paralela 6 m fuera del borde (margen 5 m)
        _lines(((190.0, 20.0), (210.0, 20.0))),  # dentro y alineada, 20 m (< 25 m)
    ],
    ids=["cruce_90", "cruce_45", "paralela_6m_fuera", "alineada_20m"],
)
def test_ca3_cruces_paralelas_fuera_y_tramos_cortos_no_cubren(road: MultiLineGeometry) -> None:
    """CA3. Dada una contraparte que solo corta la franja en cruce transversal (a 90° y a 45°), que va en paralelo fuera de la franja a más del margen de borde (6 m fuera con margen de 5 m) o que va por dentro alineada menos de 25 m, cuando se compara, entonces **no** cubre el tramo (resultado idéntico al de hoy). Y una que va en paralelo 4 m fuera del borde sí lo cubre. El margen y su porqué quedan en el ADR."""
    assert strip_border_margin_m("ign_red_transporte") == 5.0
    assert STRIP_COVER_MIN_ALIGNED_M == 25.0
    comparison = _compare(_strip(WIDE), road)
    assert comparison.previous is not None
    assert comparison.current == _as_current(comparison.previous)


def test_ca3_paralela_4m_fuera_del_borde_si_cubre() -> None:
    """CA3 (segunda parte). Y una que va en paralelo 4 m fuera del borde sí lo cubre. El margen
    y su porqué quedan en el ADR."""
    comparison = _compare(_strip(WIDE), _lines(((-10.0, 34.0), (410.0, 34.0))))
    assert comparison.previous is not None and comparison.current is not None
    assert comparison.current.measurement("longitud_cubierta_por_franja_m") > 300.0
    assert _metres(comparison.current) < _metres(comparison.previous)
    adr = next((ROOT / "docs" / "adr").glob("0102-*.md")).read_text(encoding="utf-8")
    assert "Margen de borde = tolerancia posicional de la fuente B" in adr


# --- CA4 -----------------------------------------------------------------------------------


def _run(argv: list[str]) -> int:
    parser = main._build_parser()
    return int(main._discrepancias(parser.parse_args(argv)))


def _layer_comparison(layers: Path, subject_id: str) -> TrailComparison:
    """El mismo par vía → red del IGN que compara `discrepancias`, desde las capas."""
    reader = main._trail_layer_reader(layers)
    vias = reader.get_layer("via_pecuaria_oficial", fx.INE)
    network = reader.get_layer("ign_red_transporte", fx.INE)
    assert vias is not None and network is not None
    [subject] = [t for t in vias.trails if t.identifier == subject_id]
    b = SourceRef("ign_red_transporte", network.provenance, None)
    counterparts = [
        ComparableTrail(TrailRef(t.identifier, b), t.geometry, paved_road=t.counterpart_only)
        for t in network.trails
    ]
    a = SourceRef("via_pecuaria_oficial", subject.provenance, subject.data_date)
    return _v2_view(
        compare_trail_versions(
            ComparableTrail(TrailRef(subject_id, a), subject.geometry), b, counterparts
        )
    )


def test_ca4_los_dos_casos_de_la_issue_por_la_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dados los dos casos de la issue (cruce del Tajo y sur de Aranjuez) como fixture sintética con la geometría equivalente (Diseño, §8), cuando se ejecuta `discrepancias` por la CLI, entonces con el criterio anterior sale un `SOLAPE` cuya zona incluye el ensanche o el trozo (el test lo comprueba, para que la fixture reproduzca el fallo) y con el nuevo el indicio no sale en ninguno de los dos.

    Decisión del fundador: el del sur de Aranjuez (camino de tierra) sigue saliendo y se cuenta
    aparte."""
    layers = fx.write_layers(tmp_path / "capas")
    # Con el criterio anterior, los dos son SOLAPE y la zona cae en el ensanche / el trozo.
    tajo = _layer_comparison(layers, fx.TAJO_ID)
    sur = _layer_comparison(layers, fx.SUR_ID)
    assert tajo.previous is not None and tajo.previous.kind == "SOLAPE"
    assert sur.previous is not None and sur.previous.kind == "SOLAPE"
    ox, oy = fx.TAJO_ORIGIN
    tajo_zone = tajo.previous.zone
    assert isinstance(tajo_zone, MultiLineGeometry)
    assert all(370 <= x - ox <= 630 and y - oy > 5 for line in tajo_zone.lines for x, y in line)
    sx, _ = fx.SUR_ORIGIN
    sur_zone = sur.previous.zone
    assert isinstance(sur_zone, MultiLineGeometry)
    xs = [x - sx for line in sur_zone.lines for x, _ in line]
    assert min(xs) == pytest.approx(10.0) and max(xs) == pytest.approx(740.0)

    out = tmp_path / "salida"
    assert (
        _run(
            ["discrepancias", "--municipio", fx.INE, "--entrada", str(layers), "--salida", str(out)]
        )
        == 0
    )
    printed = capsys.readouterr().out
    # Con @2 el sur (camino de tierra) seguía saliendo igual que con @1 (decisión del fundador
    # en #542) y se contaba aparte...
    assert sur.current == _as_current(sur.previous)
    # ...y desde #703 (ADR 0126, decisión del fundador del 2026-12-08) el camino de tierra
    # también cubre la franja de una vía pecuaria: con @3 ninguno de los dos sale. Desde #846 el
    # informe es @4 (mismo resultado en estas franjas rectangulares); desde #1033 es @5 y compara
    # @4 con @5.
    assert "cambio de criterio discrepancia_trazados@4 → discrepancia_trazados@5" in printed
    report = read_report(out / "interno" / f"{fx.INE}.geojson")
    assert report.criterion_id == criterion_label()
    subjects = {
        r.discrepancy.subject.trail_id
        for r in report.records
        if r.discrepancy.subject.source.kind == "via_pecuaria_oficial"
    }
    assert fx.TAJO_ID not in subjects and fx.SUR_ID not in subjects
    change = report.criterion_change
    assert change is not None
    rows = [
        r
        for r in change.rows
        if r.source_a == "via_pecuaria_oficial" and r.source_b == "ign_red_transporte"
    ]
    # @2 → @3: el sur, el único que quedaba con @2, desaparecía. Desde #846 el bloque es @3 → @4
    # y en @3 ya no salía ninguno de los dos: ni @3 ni @4 tienen indicios vía → IGN, así que el
    # bloque no lleva esa fila (comprobarlo con `all` sobre una lista vacía no probaría nada).
    assert rows == []
    assert change.unpaved_inside == ()
    document = json.loads((out / "publicable" / f"{fx.INE}.geojson").read_text(encoding="utf-8"))
    block = document["properties"]["cambio_criterio"]
    assert block["criterio_anterior"] == previous_criterion_label()  # desde #1033
    assert block["camino_sin_asfaltar_en_franja"] == []


# --- CA5 -----------------------------------------------------------------------------------


def test_ca5_el_estrechamiento_no_se_pierde(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Dado un camino que va por dentro de la franja pero mucho más estrecho que la anchura legal, cuando se ejecuta el pipeline, entonces la señal de estrechamiento (#243) lo sigue marcando con el mismo resultado que antes (no se pierde): el test ejecuta `estrechamiento-via-pecuaria` sobre una fixture con ese camino dentro de la franja, comprueba que la pieza sale `indicio` y que el módulo de #243 no lee el informe de discrepancias."""
    from parcel_intel.adapters.shapely_geometry import ShapelyPolygonClipper
    from parcel_intel.adapters.width_signal_files import GeoJsonWidthSignalWriter
    from parcel_intel.application.detect_width_narrowing import DetectWidthNarrowingUseCase
    from tests.cut_signal_support import INFRASTRUCTURE_VT, ParcelsPort, parcel, rect
    from tests.width_signal_support import TILE_SIDE_M, Layers, layer_of, piece

    # Pieza de 10 m de anchura oficial con un camino de Catastro de 3 m por dentro.
    port = ParcelsPort([parcel(INFRASTRUCTURE_VT, rect(0, 0, 1000, 3))])
    use_case = DetectWidthNarrowingUseCase(
        Layers(layer_of(piece())),
        lambda _code: port,
        ShapelyPolygonClipper(),
        GeoJsonWidthSignalWriter(tmp_path / "salida"),
        TILE_SIDE_M,
    )
    monkeypatch.setattr(main, "build_width_narrowing_use_case", lambda *a, **k: use_case)
    parser = main._build_parser()
    args = parser.parse_args(["estrechamiento-via-pecuaria", "--municipio", "28043"])
    assert main._estrechamiento_via_pecuaria(args) == 0
    data = json.loads((tmp_path / "salida" / "28043.geojson").read_text(encoding="utf-8"))
    assert [f["properties"]["resultado"] for f in data["features"]] == ["indicio"]
    src = ROOT / "src" / "parcel_intel"
    for path in (
        src / "application" / "detect_width_narrowing.py",
        src / "domain" / "width_signal.py",
        *sorted((src / "adapters" / "width_signal_files").glob("*.py")),
    ):
        text = path.read_text(encoding="utf-8")
        assert "discrepan" not in text.lower(), path


# --- CA6 -----------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def tajo_report(tmp_path_factory: pytest.TempPathFactory) -> MunicipalDiscrepancyReport:
    """Informe interno del Tajo y el sur, más una copia del sur con otro id (colisión @1)."""
    base = tmp_path_factory.mktemp("h542")
    layers = fx.write_layers(base / "capas")
    document = json.loads((layers / "vias_pecuarias" / f"{fx.INE}.geojson").read_text("utf-8"))
    twin = json.loads(json.dumps(document["features"][1]))
    twin["id"] = "VP-542-SUR-COPIA"
    document["features"].append(twin)
    (layers / "vias_pecuarias" / f"{fx.INE}.geojson").write_text(json.dumps(document), "utf-8")
    # Desde #703 (@3) el camino de tierra del sur cubre su franja y el indicio no saldría: se
    # aparta su desvío a 7 m fuera del borde (más que el margen de 5 m), así que el sur y su
    # copia siguen saliendo, iguales con @1, @2 y @3, y colisionan.
    dirt_path = layers / "camino_actual" / f"{fx.INE}.geojson"
    dirt = json.loads(dirt_path.read_text("utf-8"))
    detour_y = fx.SUR_ORIGIN[1] + 12.0
    for feature in dirt["features"]:
        feature["geometry"]["coordinates"] = [
            [x, y + 5.0 if y == detour_y else y] for x, y in feature["geometry"]["coordinates"]
        ]
    dirt_path.write_text(json.dumps(dirt), "utf-8")
    out = base / "salida"
    with contextlib.redirect_stdout(io.StringIO()):
        assert (
            _run(
                [
                    "discrepancias",
                    "--municipio",
                    fx.INE,
                    "--entrada",
                    str(layers),
                    "--salida",
                    str(out),
                ]
            )
            == 0
        )
    return read_report(out / "interno" / f"{fx.INE}.geojson")


def test_ca6_predecesor_ids_anteriores_y_colisiones(
    tajo_report: MunicipalDiscrepancyReport, tmp_path: Path
) -> None:
    """CA6. Dado el cambio de criterio, cuando se publican los indicios, entonces `criterio` pasa a `discrepancia_trazados@2` y, según el ADR 0097 y el nuevo (Diseño, §5): el id público del mismo indicio con el criterio anterior (misma fuente A, trazado A y fuente B) está en `ids_anteriores` de todas sus features (con y sin eje); un indicio anterior que desaparece no está en ningún `ids_anteriores` (el visor muestra «tramo no publicado», no otro indicio); un id anterior que colisionaba no se hereda; y ningún id anterior está en los `ids_anteriores` de dos indicios distintos (si pasara, falla el municipio)."""
    report = tajo_report
    assert report.criterion_id == criterion_label()
    vias = [
        r for r in report.records if r.discrepancy.subject.source.kind == "via_pecuaria_oficial"
    ]
    # Las dos copias del sur daban con @1 el mismo id base: colisión, no se hereda.
    assert {r.discrepancy.subject.trail_id for r in vias} == {fx.SUR_ID, "VP-542-SUR-COPIA"}
    assert all(r.predecessor_public_id is None for r in vias)
    assert all(r.earlier_public_ids == () for r in vias)  # ni con @1 (#703)
    # El del Tajo desaparece: su id @1 no es el predecesor de nadie.
    layers = fx.write_layers(tmp_path / "capas")
    tajo = _layer_comparison(layers, fx.TAJO_ID)
    assert tajo.current is None and tajo.previous is not None
    gone = detection.indicio_public_base_id(tajo.previous)
    assert all(r.predecessor_public_id != gone for r in report.records)

    # Sin eje: (predecesor,); con eje: (indicio, predecesor) en cada tramo (H459 lo cubre con
    # el escenario completo: `test_ca3_…` y `test_ca5_…` de test_historia_459.py).
    from parcel_intel.domain.discrepancy_policy import redact_for_publication

    single = dataclasses.replace(
        redact_for_publication(report),
        records=tuple(
            dataclasses.replace(r, predecessor_public_id="0123456789abcdef")
            for r in redact_for_publication(report).records
            if r.discrepancy.subject.trail_id == fx.SUR_ID
        ),
    )
    images, notes = indicio_images(single)
    build = build_discrepancy_layer(
        single,
        indicio_tables(single),
        images=images,
        images_notes=notes,
        stretches=no_axis_stretches(single),
    )
    assert build.publication is not None
    [item] = build.publication.content.items
    assert item.previous_ids == ("0123456789abcdef",)
    assert item.card.criterion == criterion_label().replace("@", " v")

    # Un mismo id anterior en dos indicios distintos hace fallar el municipio.
    shared = dataclasses.replace(
        redact_for_publication(report),
        records=tuple(
            dataclasses.replace(r, predecessor_public_id="0123456789abcdef")
            for r in redact_for_publication(report).records
            if r.discrepancy.subject.source.kind == "via_pecuaria_oficial"
        ),
    )
    images, notes = indicio_images(shared)
    with pytest.raises(StretchNotPublishableError) as caught:
        build_discrepancy_layer(
            shared,
            indicio_tables(shared),
            images=images,
            images_notes=notes,
            stretches=no_axis_stretches(shared),
        )
    assert str(caught.value) == PREDECESSOR_SHARED or caught.value.args[0] == PREDECESSOR_SHARED


# --- CA7 -----------------------------------------------------------------------------------


def _tajo(ring: tuple[Point, ...]) -> Geometry:
    return _strip(ring)


def test_ca7_un_test_por_tipo_afectado() -> None:
    """CA7. Dado cada tipo de indicio, hay un test por tipo afectado (Diseño, §6): `SOLAPE` que encoge y que desaparece; `AUSENTE_EN_FUENTE` que pasa a ninguno y que pasa a `SOLAPE`; `DESPLAZAMIENTO` de Catastro → IGN que pasa a ninguno; y un `DESPLAZAMIENTO` vía → IGN (que no se conserva) que pasa a `SOLAPE` y aparece. Sin ninguna llamada a un LLM.

    «`AUSENTE_EN_FUENTE` que pasa a ninguno» y «`DESPLAZAMIENTO` de Catastro → IGN que pasa a
    ninguno» no se pueden construir (ver el docstring del módulo): se prueba que pasan a
    `SOLAPE` con lo no cubierto solo en las cabeceras."""
    road = _lines(fx.TAJO_ROAD)
    # SOLAPE que encoge (ensanche de 70 m del diseño) y que desaparece (50 m, CA4).
    shrinks = _compare(_tajo(fx.TAJO_RING_DESIGN), road)
    assert shrinks.previous is not None and shrinks.previous.kind == "SOLAPE"
    assert shrinks.current is not None and shrinks.current.kind == "SOLAPE"
    assert _metres(shrinks.current) < _metres(shrinks.previous)
    assert shrinks.current.confidence < shrinks.previous.confidence
    gone = _compare(_tajo(fx.TAJO_RING), road)
    assert gone.previous is not None and gone.previous.kind == "SOLAPE"
    assert gone.current is None

    # AUSENTE_EN_FUENTE que pasa a SOLAPE: franja de 140 m y carretera dentro a 47 m del
    # pseudo-eje (más que el radio de 33,5 m), sin llegar a las cabeceras.
    cañada = _strip(_rect(0.0, -70.0, 600.0, 70.0))
    absent = _compare(cañada, _lines(((100.0, 60.0), (500.0, 60.0))))
    assert absent.previous is not None and absent.previous.kind == "AUSENTE_EN_FUENTE"
    assert absent.current is not None and absent.current.kind == "SOLAPE"
    assert _metres(absent.current) < _metres(absent.previous)

    # DESPLAZAMIENTO de Catastro VT → IGN: franja de Catastro de 30 m con la carretera a 10 m
    # del borde; con @1 desplazamiento (todo fuera de 7,07 m), con @2 solape en las cabeceras.
    # (h = 13,95 m: la carretera, de x = 30 a 370, queda a más de 7,07 m de todo pseudo-eje.)
    vt = _strip(_rect(0.0, -15.0, 400.0, 15.0))
    moved = _compare(vt, _lines(((30.0, 12.0), (370.0, 12.0))), a=_source("catastro_vt"))
    assert moved.previous is not None and moved.previous.kind == "DESPLAZAMIENTO"
    assert moved.current is not None and moved.current.kind == "SOLAPE"
    assert _metres(moved.current) < _metres(moved.previous)

    # DESPLAZAMIENTO vía → IGN (no se conserva) que pasa a SOLAPE y aparece (CA1).
    appears = _compare(_strip(WIDE), ROAD_INSIDE)
    assert appears.previous is not None and appears.previous.kind == "DESPLAZAMIENTO"
    assert appears.current is not None and appears.current.kind == "SOLAPE"

    # Sin LLM: ni el criterio ni la detección importan nada de LLM.
    src = ROOT / "src" / "parcel_intel" / "domain"
    for name in ("strip_cover.py", "discrepancy.py", "discrepancy_detection.py"):
        text = (src / name).read_text(encoding="utf-8").lower()
        assert "llm" not in text and "deepseek" not in text, name


def test_ca7_aparece_en_el_informe() -> None:
    """CA7 (aparece). Un `DESPLAZAMIENTO` vía → IGN que no se conservaba pasa a `SOLAPE` y
    aparece en el informe, contado en `aparecen`."""
    from parcel_intel.domain.discrepancy_report import TrailLayer
    from parcel_intel.domain.trail import Trail

    prov = VIA.provenance
    via = Trail(
        identifier="VP-1",
        source="via_pecuaria_oficial",
        role="via",
        name=None,
        trail_type=None,
        municipality_code="28043",
        geometry=_strip(WIDE),
        provenance=prov,
        data_date=None,
        character="sintético",
    )
    road = Trail(
        identifier="IGN-1",
        source="ign_red_transporte",
        role="via",
        name=None,
        trail_type=None,
        municipality_code="28043",
        geometry=ROAD_INSIDE,
        provenance=prov,
        data_date=None,
        character="sintético",
        counterpart_only=True,
    )
    report = detection.detect_municipal_discrepancies(
        "28043",
        [
            TrailLayer("via_pecuaria_oficial", "28043", prov, (via,)),
            TrailLayer("ign_red_transporte", "28043", prov, (road,)),
        ],
        [],
    )
    kinds = [(r.discrepancy.subject.trail_id, r.discrepancy.kind) for r in report.records]
    assert ("VP-1", "SOLAPE") in kinds
    assert report.criterion_change is not None
    # Aparece con @2 frente a @1 (vista de #542)...
    appears = _compare(_strip(WIDE), ROAD_INSIDE)
    assert appears.previous is not None and appears.previous.kind == "DESPLAZAMIENTO"
    assert appears.current is not None and appears.current.kind == "SOLAPE"
    # ...y desde #703 el informe compara el anterior con el actual: ya salía, así que no
    # «aparece». Desde #1033 su predecesor es el @4, `predecesores_anteriores` lleva el @3 y el @2
    # y no hay @1 (era un DESPLAZAMIENTO, que no se conserva).
    assert report.criterion_change.appeared == ()
    [record] = [r for r in report.records if r.discrepancy.subject.trail_id == "VP-1"]
    assert record.predecessor_public_id is not None
    assert len(record.earlier_public_ids) == 2


# --- CA8, CA9, CA10, CA12, CA13 (pasada real, local) ---------------------------------------


def _real_layers_available() -> bool:
    return all((DERIVED / "vias_pecuarias" / f"{ine}.geojson").is_file() for ine in AMBITO)


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca8_ca9_ca13_pasada_real_del_ambito(capsys: pytest.CaptureFixture[str]) -> None:
    """CA8. [integración, `fuera_de_ci`] Dado el ámbito de 7 municipios con las capas derivadas ya generadas, cuando se ejecuta `discrepancias --ambito`, entonces cada informe interno lleva el bloque `cambio_criterio` y el test escribe `data/derived/validacion/cambio_criterio_discrepancias.json` y la tabla de la PR: por municipio, par de fuentes y tipo, indicios y metros que desaparecen, cuántos cambian de tipo, de zona o de confianza, cuántos no cambian y cuántos aparecen. Sin record_id, trail_id, candidate_id ni referencias catastrales.

    También escribe la muestra de CA9 (`muestra_cambio_criterio.json`) y mide el tiempo de CA13."""
    if not _real_layers_available():
        pytest.skip("faltan las capas derivadas reales en data/derived (pasada local)")
    from parcel_intel.cli.main import build_discrepancy_use_case

    table: dict[str, object] = {}
    sample: dict[str, list[dict[str, object]]] = {}
    started = time.monotonic()
    use_case = build_discrepancy_use_case(DERIVED, DERIVED / "discrepancias")
    for ine in AMBITO:
        report = use_case.execute(ine)
        change = report.criterion_change
        assert change is not None
        table[ine] = {
            "filas": [dataclasses.asdict(row) for row in change.rows],
            "aparecen": [dataclasses.asdict(row) for row in change.appeared],
            "camino_sin_asfaltar_en_franja": [
                dataclasses.asdict(row) for row in change.unpaved_inside
            ],
        }
        picked = [i for i in change.items if i.current_kind is None or i.lost_m >= 100.0][:5]
        sample[ine] = [
            {
                "id_anterior": item.previous_public_id,
                "tipo_anterior": item.previous_kind,
                "tipo_actual": item.current_kind,
                "metros_perdidos": item.lost_m,
                "bbox_25830": item.covered_bbox,
            }
            for item in picked
        ]
    elapsed = time.monotonic() - started
    out = DERIVED / "validacion"
    out.mkdir(parents=True, exist_ok=True)
    text = json.dumps(
        {"municipios": table, "segundos": round(elapsed, 1)}, ensure_ascii=False, indent=1
    )
    assert "record_id" not in text and "trail_id" not in text and "candidate" not in text
    (out / "cambio_criterio_discrepancias.json").write_text(text + "\n", encoding="utf-8")
    (out / "muestra_cambio_criterio.json").write_text(
        json.dumps(sample, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    print(text)


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca9_muestra_revisada_a_ojo() -> None:
    """CA9. [integración, `fuera_de_ci`] Dada la muestra del Diseño (§9) de los indicios publicables que desaparecen o pierden ≥ 100 m, revisada a ojo con la ortofoto actual y la de 1956-1957, entonces el resultado queda en la PR (por indicio: id público anterior, municipio, metros, «camino visible hoy dentro de la franja» sí/no/dudoso y «corte real» sí/no). Pasa si ningún caso es «corte real»; con uno, la historia no se da por buena y se consulta al fundador. Los «dudoso» se listan para él."""
    reviewed = DERIVED / "validacion" / "muestra_cambio_criterio_revisada.json"
    if not reviewed.is_file():
        pytest.skip("la revisión a ojo de la muestra se anota en local (pendiente-local)")
    rows = json.loads(reviewed.read_text(encoding="utf-8"))
    assert all(row["corte_real"] == "no" for row in rows)


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca10_medicion_antes_y_despues() -> None:
    """CA10. [integración, `fuera_de_ci`] Dado el conjunto de validación (`docs/validacion/casos.json`, ampliado por #539 si ya está fusionada), cuando se ejecuta `medir-candidatos` antes y después (`discrepancias` → `candidatos-corte --sin-red` → `medir-candidatos`), entonces cobertura y precisión (cota inferior) no empeoran, y el informe antes/después va en la PR."""
    before = DERIVED / "validacion" / "medicion_antes_542.json"
    after = DERIVED / "validacion" / "medicion.json"
    if not (before.is_file() and after.is_file()):
        pytest.skip("las mediciones antes/después se generan en local (pendiente-local)")
    a = json.loads(before.read_text(encoding="utf-8"))
    b = json.loads(after.read_text(encoding="utf-8"))
    for key in ("cobertura", "precision"):
        old, new = a.get(key, {}).get("valor"), b.get(key, {}).get("valor")
        if old is not None and new is not None:
            assert new >= old, key


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca12_revisiones_de_candidatos_tras_regenerar(capsys: pytest.CaptureFixture[str]) -> None:
    """CA12. [integración, `fuera_de_ci`] (nuevo, del arquitecto) Dado 28043 con sus revisiones de `curated/candidatos/28043/`, cuando se regeneran los candidatos tras el cambio, entonces la PR da, sin candidate_id: candidatos antes y después, cuántos cambian de tramo y cuántas revisiones quedan caducadas o huérfanas según `revision-candidatos --municipio 28043`. Es información para el fundador, no condición de paso."""
    if not (DERIVED / "candidatos" / "interno" / "28043.geojson").is_file():
        pytest.skip("faltan los candidatos internos de 28043 (pasada local)")
    parser = main._build_parser()
    args = parser.parse_args(["revision-candidatos", "--municipio", "28043"])
    with contextlib.suppress(SystemExit):
        main._revision_candidatos(args)
    summary = [
        line
        for line in capsys.readouterr().out.splitlines()
        if "caducad" in line or "huérfan" in line
    ]
    print("\n".join(summary))


def test_ca13_previous_coincide_con_la_implementacion_anterior() -> None:
    """CA13. (nuevo, del arquitecto) Dado un sujeto y contrapartes cualesquiera de los tests de #14, cuando se compara, entonces `compare_trail_versions(...).previous` coincide campo a campo con el resultado de la implementación anterior (criterio `@1`) y `compare_trail(...)` devuelve `current`. Y `discrepancias --ambito` (CA8) no tarda más del doble que antes; el tiempo de antes y el de después van en la PR.

    El tiempo se mide en la pasada local (`test_ca8_ca9_ca13_pasada_real_del_ambito`)."""
    v = _source("via_pecuaria_oficial")
    cases: list[tuple[ComparableTrail, SourceRef, list[ComparableTrail]]] = []
    shapes: list[Geometry | MultiLineGeometry] = [
        _strip(WIDE),
        _strip(fx.TAJO_RING),
        _strip(fx.TAJO_RING_DESIGN),
        _strip(WIDE, _rect(0.0, 1000.0, 400.0, 1060.0)),
        _lines(((0.0, 0.0), (100.0, 0.0))),
        _lines(((0.0, 0.0), (100.0, 0.0), (100.0, 80.0)), ((300.0, 0.0), (400.0, 10.0))),
    ]
    roads = [
        ROAD_INSIDE,
        _lines(fx.TAJO_ROAD),
        _lines(((0.0, 12.0), (100.0, 12.0))),
        _lines(((0.0, 40.0), (100.0, 40.0)), ((200.0, -5.0), (420.0, 5.0))),
        _lines(((200.0, -100.0), (200.0, 100.0))),
    ]
    for shape in shapes:
        for b in (IGN, CAT, _source("planimetria_historica")):
            for paved in (True, False):
                counterparts = [
                    ComparableTrail(TrailRef(f"R{k}", b), road, paved_road=paved)
                    for k, road in enumerate(roads)
                ]
                cases.append((ComparableTrail(TrailRef("S", v), shape), b, counterparts))
                cases.append((ComparableTrail(TrailRef("S", v), shape), b, counterparts[:1]))
    assert len(cases) > 50
    cases.extend(_historia_14_cases())
    for subject, b, counterparts in cases:
        try:
            expected = compare_trail_v1(subject, b, counterparts)
        except NonMetricCrsError:
            with pytest.raises(NonMetricCrsError):
                compare_trail_versions(subject, b, counterparts)
            continue
        versions = compare_trail_versions(subject, b, counterparts)
        assert (versions.ancestors[-1] if versions.ancestors else None) == expected  # @1
        assert compare_trail(subject, b, counterparts) == versions.current


def _historia_14_cases() -> list[tuple[ComparableTrail, SourceRef, list[ComparableTrail]]]:
    """Los sujetos y contrapartes de `test_historia_14.py`, tal cual: se ejecutan sus tests
    con `compare_trail` envuelta para grabar cada llamada (lección de la historia 0014: las
    geometrías hechas a mano de #14 son el caso de regresión del criterio)."""
    from tests.acceptance import test_historia_14 as h14

    recorded: list[tuple[ComparableTrail, SourceRef, list[ComparableTrail]]] = []

    def recording(
        subject: ComparableTrail, b: SourceRef, others: Sequence[ComparableTrail]
    ) -> Discrepancy | None:
        recorded.append((subject, b, list(others)))
        return compare_trail(subject, b, others)

    tests = [
        getattr(h14, name)
        for name in sorted(dir(h14))
        if name.startswith("test_") and callable(getattr(h14, name))
    ]
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(h14, "compare_trail", recording)
        for test in tests:
            if inspect.signature(test).parameters:
                continue
            test()
    # #14 compara franjas (CA8, CA10, CA13 con la Vereda de la Mesa real) y polilíneas.
    assert len(recorded) >= 20
    assert any(isinstance(s.shape, Geometry) and s.shape.rings for s, _, _ in recorded)
    return recorded

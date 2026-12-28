"""Historia #458: tramos continuos y ordenados de cada indicio sobre el eje de su vía (interno).
ADR 0091.

Tres escenarios:
- `escenario` (CA1, CA3, CA4, CA5, CA7, CA8, CA11, CA12): las 7 respuestas reales de la IDEM
  llenan la caché, `vias-pecuarias-municipios` y `discrepancias` escriben la capa y el informe
  interno de Colmenar con un camino SINTÉTICO sobre parte de la Vereda de la Mesa
  (`tests/fixtures/tramos_indicio/escenario.py`), y `tramos-indicio` lee todo sin red.
- franjas sintéticas en EPSG:25830 con X ≈ 460 000 (CA2, CA10) por el caso de uso con el
  adapter real de Voronoi (`tests/fixtures/tramos_indicio/sinteticos.py`).
- el Bloque 0 (CA9): el eje de los 67 elementos de las 7 fixtures reales con el código de
  producción.

CA6 tiene dos partes: el formato de la salida (con el escenario) y la pasada real del ámbito,
que es local (`integration` + `fuera_de_ci`, `pendiente-local`).
"""

import functools
import hashlib
import json
import re
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import shapely
from shapely.geometry import LineString, Polygon

from parcel_intel.adapters.discrepancy_files import (
    GeoJsonDiscrepancyReportReader,
    GeoJsonDiscrepancyWriter,
)
from parcel_intel.adapters.indicio_stretch_files.json_writer import (
    IndicioStretchFileError,
    report_to_json_text,
)
from parcel_intel.adapters.shapely_geometry.strip_skeleton import ShapelyStripSkeleton
from parcel_intel.cli import main
from parcel_intel.domain import indicio_stretches as st
from parcel_intel.domain import strip_axis as sa
from parcel_intel.domain.discrepancy_report import MunicipalDiscrepancyReport
from parcel_intel.domain.geometry import bbox_with_margin
from parcel_intel.domain.indicio_pieces import indicio_pieces
from parcel_intel.domain.livestock_trail import LIVESTOCK_TRAIL_TYPE_ROLE, LivestockTrail
from parcel_intel.domain.livestock_trail_route import build_routes, route_id
from parcel_intel.domain.published_discrepancy import is_publishable_indicio, public_indicio_id
from parcel_intel.ports.errors import StripSkeletonUnavailableError
from tests.fixtures.tramos_indicio import escenario as esc
from tests.fixtures.tramos_indicio import sinteticos as syn
from tests.municipal_layer_fixtures import municipal_boundaries, prepare_cache

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]
INE = esc.INE
MESA_ROUTE = "vp-2804303"


# --- Utilidades ------------------------------------------------------------------------


def _run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    args = main._build_parser().parse_args(argv)
    code: int = args.func(args)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _args(
    scenario: esc.Escenario, salida: Path, *codes: str, entrada: Path | None = None
) -> list[str]:
    argv = ["tramos-indicio"]
    for code in codes or (INE,):
        argv += ["--municipio", code]
    return [
        *argv,
        "--entrada",
        str(entrada or scenario.interno),
        "--cache",
        str(scenario.raw),
        "--salida",
        str(salida),
    ]


def _load(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text("utf-8"))
    return data


def _by_route(data: dict[str, Any], route: str, kind: str | None = None) -> dict[str, Any]:
    found: list[dict[str, Any]] = [
        i for i in data["indicios"] if i["via"] == route and (kind is None or i["tipo"] == kind)
    ]
    assert len(found) == 1
    return found[0]


def _strings(value: object) -> Iterator[str]:
    if isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, str):
        yield value


def _internal_report(scenario: esc.Escenario) -> MunicipalDiscrepancyReport:
    return GeoJsonDiscrepancyReportReader(scenario.interno).get_report(INE)


def _point_line_distance(
    point: tuple[float, float], line: tuple[tuple[float, float], ...]
) -> float:
    return float(LineString(line).distance(shapely.Point(point)))


@pytest.fixture(scope="module")
def scenario(tmp_path_factory: pytest.TempPathFactory) -> esc.Escenario:
    return esc.build(tmp_path_factory.mktemp("h458"))


@pytest.fixture(scope="module")
def result(scenario: esc.Escenario, tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    salida = tmp_path_factory.mktemp("h458-salida")
    args = main._build_parser().parse_args(_args(scenario, salida))
    assert args.func(args) == 0
    data = _load(salida / f"{INE}.json")
    data["_ruta"] = str(salida / f"{INE}.json")
    return data


# --- CA1 ---------------------------------------------------------------------------------


def test_ca1_trozos_proyectados_sobre_el_eje_en_tramos_continuos(
    scenario: esc.Escenario, result: dict[str, Any]
) -> None:
    """CA1. Dado un indicio publicable cuyo sujeto es una vía pecuaria con eje calculable,
    cuando se calculan sus tramos, entonces cada trozo se proyecta sobre el eje de la vía
    (`vp-…`), los trozos de los dos bordes de la franja se unifican y el resultado son tramos
    continuos con `km_inicio` < `km_fin` (metros, EPSG:25830), ordenados por `km_inicio` y sin
    solapes entre sí."""
    mesa = _by_route(result, MESA_ROUTE, "SOLAPE")
    assert mesa["motivo"] is None
    # El camino sintético parte la pieza de Colmenar en dos; cada lado da dos bordes: 4 trozos.
    assert len(mesa["trozos"]) == 4
    tramos = mesa["tramos"]
    assert len(tramos) == 2  # los dos bordes de cada lado se unifican en un solo tramo
    for tramo in tramos:
        assert tramo["km_inicio"] < tramo["km_fin"]
    assert [t["km_inicio"] for t in tramos] == sorted(t["km_inicio"] for t in tramos)
    assert tramos[0]["km_fin"] < tramos[1]["km_inicio"]
    # El hueco entre tramos es el del camino (± el radio de la tolerancia de discrepancias).
    desde, hasta = scenario.camino_km
    assert abs(tramos[0]["km_fin"] - desde) < 30.0
    assert abs(tramos[1]["km_inicio"] - hasta) < 30.0
    # Cada tramo lo comparten los dos bordes de su lado.
    usados = [t["tramo"] for t in mesa["trozos"]]
    assert sorted(usados) == sorted([tramos[0]["id"]] * 2 + [tramos[1]["id"]] * 2)
    # Todos los indicios con eje: tramos ordenados, sin solapes y en metros. Desde #904
    # (ADR 0160) el orden es (eje, km) y los solapes se miran dentro de cada eje.
    for indicio in result["indicios"]:
        kms = [(t["eje"], t["km_inicio"], t["km_fin"]) for t in indicio["tramos"]]
        assert kms == sorted(kms)
        assert all(a < b for _, a, b in kms)
        assert all(
            kms[i][2] < kms[i + 1][1] for i in range(len(kms) - 1) if kms[i][0] == kms[i + 1][0]
        )


# --- CA2 ---------------------------------------------------------------------------------


def _straight_case(*pieces: tuple[float, float]) -> st.IndicioStretches:
    """Franja recta de 2000 × 20 m; cada trozo es un segmento del eje (de x0 a x1)."""
    ring = syn.strip_along(((syn.X, syn.Y), (syn.X + 2000.0, syn.Y)), 10.0)
    zone = syn.lines(*(((syn.X + a, syn.Y), (syn.X + b, syn.Y)) for a, b in pieces))
    uc, sink = syn.use_case(
        syn.report(syn.record("a" * 16, zone, "2804399")),
        syn.FakeLayers(syn.layer(syn.trail("2804399", [ring]))),
    )
    report = uc.execute(syn.INE)
    assert report is not None
    [indicio] = report.indicios
    return indicio


def test_ca2_fusion_de_huecos_y_tramos_muy_cortos_marcados() -> None:
    """CA2. Dado un indicio con trozos contiguos o que se solapan al proyectarse (huecos de
    hasta un umbral de fusión), cuando se calculan sus tramos, entonces se funden en un solo
    tramo; y los tramos más cortos que el umbral mínimo se marcan (`muy_corto`) y se cuentan,
    nunca se descartan en silencio. Ambos umbrales son valores iniciales NO validados,
    constantes con nombre y fijados tras medir sobre los datos reales (ver CA6)."""
    gap = st.STRETCH_MERGE_GAP_M
    # Contiguos, solapados y con un hueco igual al umbral (inclusivo): un solo tramo.
    fused = _straight_case((100.0, 300.0), (250.0, 500.0), (500.0 + gap, 800.0))
    [stretch] = fused.stretches
    assert stretch.km_start < 110.0 and stretch.km_end > 790.0
    assert {p.stretch_id for p in fused.pieces} == {stretch.stretch_id}
    # Un hueco mayor que el umbral separa; el tramo corto (< 50 m) se marca y se conserva.
    split = _straight_case((100.0, 800.0), (800.0 + gap + 5.0, 800.0 + gap + 35.0))
    assert len(split.stretches) == 2
    short = split.stretches[1]
    assert short.too_short and short.length_m < st.STRETCH_MIN_LENGTH_M
    assert not split.stretches[0].too_short
    assert split.pieces[1].stretch_id == short.stretch_id
    # Constantes con nombre y declaradas como no validadas en el fichero.
    assert st.STRETCH_MERGE_GAP_M == 25.0 and st.STRETCH_MIN_LENGTH_M == 50.0
    text = report_to_json_text(st.MunicipalIndicioStretchReport(syn.INE, "c", (split,), (), ()))
    data = json.loads(text)
    assert data["umbrales"]["hueco_fusion_m"] == st.STRETCH_MERGE_GAP_M
    assert data["umbrales"]["longitud_minima_m"] == st.STRETCH_MIN_LENGTH_M
    assert data["umbrales"]["nota"] == "valores iniciales no validados"
    assert data["resumen"]["muy_cortos"] == 1 and data["resumen"]["tramos"] == 2


# --- CA3 ---------------------------------------------------------------------------------


def test_ca3_campos_de_cada_tramo_e_id_estable(
    scenario: esc.Escenario, result: dict[str, Any]
) -> None:
    """CA3. Dado el resultado, cuando se lee, entonces cada tramo lleva `km_inicio`, `km_fin`,
    municipio(s) (`municipio`: el del informe, donde cae el tramo; `municipios_via`: los de la
    vía con trozo no astilla, como `vias.json`), tipo de discrepancia y un **id estable de
    tramo** (derivado de `record_id`, `route_id` y los extremos redondeados; la regla exacta y
    su estabilidad ante cambios de la zona la fija el ADR)."""
    layers = prepare_cache(scenario.raw.parent / "ca3-raw", esc.TODAY)
    routes = {r.route_id: r.municipalities for r in build_routes(layers).routes}
    shared = {i["via"] for i in result["indicios"] if i["tramos"] and len(routes[i["via"]]) > 1}
    assert "vp-2801301" in shared  # el Cordel de Titulcia cruza Chinchón y Colmenar
    seen = 0
    for indicio in result["indicios"]:
        assert indicio["tipo"] in {"AUSENTE_EN_FUENTE", "DESPLAZAMIENTO", "SOLAPE"}
        for tramo in indicio["tramos"]:
            seen += 1
            assert set(tramo) == {
                "id",
                "km_inicio",
                "km_fin",
                "longitud_m",
                "muy_corto",
                "parte_en_municipio",
                "municipio",
                "municipios_via",
                "geometria",
                "eje",  # #904 (ADR 0160): 0 en el eje principal
            }
            assert tramo["municipio"] == INE
            assert tramo["municipios_via"] == list(routes[indicio["via"]])
            assert tramo["longitud_m"] == pytest.approx(tramo["km_fin"] - tramo["km_inicio"])
            # Id: la regla del ADR con los extremos redondeados a metro (floor(x + 0,5)) sobre
            # los km sin redondear (el fichero los da a 0,01: ± 0,005).
            candidates = {
                st.stretch_id(
                    indicio["indicio"],
                    sa.axis_key(indicio["via"], tramo["eje"]),  # #904: `vp-…~n` en un ramal
                    tramo["km_inicio"] + a,
                    tramo["km_fin"] + b,
                )
                for a in (-0.005, 0.0, 0.005)
                for b in (-0.005, 0.0, 0.005)
            }
            assert tramo["id"] in candidates
    assert seen > 0


# --- CA4 ---------------------------------------------------------------------------------


def test_ca4_tabla_de_trazabilidad_de_cada_trozo(
    scenario: esc.Escenario, result: dict[str, Any]
) -> None:
    """CA4. Dada la trazabilidad, cuando se lee, entonces existe una tabla que lleva cada
    (`record_id`, k de trozo) del indicio actual al id de su tramo nuevo (y marca los trozos
    que no caen en ninguno, con motivo), de modo que enlaces, revisión (#168) e inventario
    (#288) puedan rastrearse. Cada id actual aparece en la tabla exactamente una vez por
    trozo."""
    internal = _internal_report(scenario)
    expected = {
        r.record_id: len(indicio_pieces(r.discrepancy.zone))
        for r in internal.records
        if is_publishable_indicio(r.discrepancy)
    }
    got = {i["indicio"]: i for i in result["indicios"]}
    assert set(got) == set(expected)
    for record_id, count in expected.items():
        indicio = got[record_id]
        assert [p["trozo"] for p in indicio["trozos"]] == list(range(count))
        ids = {t["id"] for t in indicio["tramos"]}
        for piece in indicio["trozos"]:
            if piece["tramo"] is None:
                assert piece["motivo"] in {
                    "indicio_sin_eje",
                    "fuera_del_eje",
                    "salto_de_proyeccion",
                    "sin_longitud_sobre_eje",
                }
                assert piece["otros_tramos"] == []
            else:
                assert piece["motivo"] is None
                assert piece["tramo"] in ids
                assert set(piece["otros_tramos"]) <= ids - {piece["tramo"]}


# --- CA5 ---------------------------------------------------------------------------------


def test_ca5_sin_eje_conserva_sus_trozos_con_motivo(
    scenario: esc.Escenario, result: dict[str, Any]
) -> None:
    """CA5. Dado un indicio cuyo sujeto no es una vía pecuaria, o cuya vía no tiene eje
    calculable (sin geometría, solo astillas, bucle o varias partes que el método no sabe
    ordenar), cuando se calcula, entonces conserva su forma actual (sus trozos tal cual) con
    un motivo explícito de cerrado (`sin_eje_via_no_pecuaria`, `sin_eje_sin_geometria`,
    `sin_eje_no_ordenable`…); nunca se omite ni se fuerza un eje."""
    # Real: 2804301 (Colmenar) se ramifica. Desde #904 (ADR 0160) ya no queda sin eje: tiene un
    # ramal y su indicio sale por tramos (lo prueba `test_historia_904.py`). La 2801309 (tres
    # partes que no se encadenan) y la 2817001 son astillas reales del límite: desde #792 ya no
    # son sujeto y no salen.
    ramificada = _by_route(result, "vp-2804301")
    assert ramificada["motivo"] is None and ramificada["tramos"]
    assert not [i for i in result["indicios"] if i["via"] in ("vp-2801309", "vp-2817001")]
    # Desde #853 el abrevadero real (280430B) es `anejo` al leer la capa y ya no es sujeto: sin
    # indicio. `sin_eje_anejo` sigue vivo para informes que lo contengan (test unitario).
    assert not [i for i in result["indicios"] if i["via"] == "vp-280430B"]
    # Sintético: sujeto que no es vía pecuaria y vía con solo una astilla.
    ring = syn.strip_along(((syn.X, syn.Y), (syn.X + 500.0, syn.Y)), 10.0)
    sliver = syn.strip_along(((syn.X, syn.Y + 900), (syn.X + 500.0, syn.Y + 900)), 0.2)
    zone = syn.lines(((syn.X, syn.Y), (syn.X + 300.0, syn.Y)))
    uc, _ = syn.use_case(
        syn.report(
            syn.record(
                "a" * 16,
                zone,
                "R-1",
                subject="ign_red_transporte",
                counterpart="via_pecuaria_oficial",
            ),
            syn.record("b" * 16, zone, "2804398"),
            syn.record("c" * 16, zone, "2804399"),
            syn.record("d" * 16, zone, "2804397"),
        ),
        syn.FakeLayers(
            syn.layer(
                syn.trail("2804398", [sliver]),
                syn.trail("2804399", [ring]),
                # Vía sintética no astilla con tres partes que no se encadenan (hueco > 250 m):
                # sustituye a la 2801309 real (astilla del límite desde #792). Desde #904 tiene
                # eje (principal y dos partes) y el indicio, lejos de él, queda sin tramos.
                syn.trail(
                    "2804397",
                    [
                        syn.strip_along(
                            ((syn.X, syn.Y + 2000), (syn.X + 500.0, syn.Y + 2000)), 10.0
                        ),
                        syn.strip_along(
                            ((syn.X + 900, syn.Y + 2000), (syn.X + 1400.0, syn.Y + 2000)), 10.0
                        ),
                        syn.strip_along(
                            ((syn.X + 1800, syn.Y + 2000), (syn.X + 2300.0, syn.Y + 2000)), 10.0
                        ),
                    ],
                ),
            )
        ),
    )
    report = uc.execute(syn.INE)
    assert report is not None
    reasons = [(i.record_id[0], i.no_axis_reason, i.no_axis_detail) for i in report.indicios]
    assert reasons == [
        ("a", "sin_eje_via_no_pecuaria", None),
        ("b", "sin_eje_sin_geometria", "sin_geometria"),
        ("c", None, None),
        ("d", "sin_tramos_sobre_eje", None),
    ]
    assert [len(i.pieces) for i in report.indicios] == [1, 1, 1, 1]
    assert report.indicios[0].route_id is None


# --- CA6 ---------------------------------------------------------------------------------

LINE_RE = re.compile(
    r"^(?P<ine>\d{5}): (?P<n>\d+) indicios \(con eje=(?P<con>\d+), sin eje=(?P<sin>\d+)"
    r"(?:: (?P<motivos>[a-z_=0-9, ]+))?\), (?P<t>\d+) tramos \(muy_corto=(?P<mc>\d+)\), "
    r"trozos=(?P<k>\d+) \(sin tramo=(?P<st>\d+)(?:: [a-z_=0-9, ]+)?\), "
    r"fuera del municipio \(indicios=\d+, trozos=\d+\), "
    r"no significativos \(indicios=\d+, tramos=\d+, trozos=\d+\) -> .+\.json$"  # #843
)
HIST_RE = re.compile(
    r"^(?P<ine>\d{5}): longitudes de tramo: <25=\d+ 25-50=\d+ 50-100=\d+ 100-250=\d+ "
    r"250-500=\d+ 500-1000=\d+ >=1000=\d+$"
)


def test_ca6_resumen_por_municipio_en_la_salida(
    scenario: esc.Escenario, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6 (formato). Dados los 7 municipios del ámbito, cuando se ejecuta el comando,
    entonces imprime por municipio cuántos indicios se ordenan, cuántos quedan sin eje (por
    motivo), cuántos tramos salen, cuántos son `muy_corto` y la distribución de longitudes."""
    code, out, _ = _run(_args(scenario, tmp_path / "salida"), capsys)
    assert code == 0
    line, hist, secondary = out.strip().splitlines()
    assert secondary.startswith(f"{INE}: ejes secundarios (#904): vias=1, ")
    match = LINE_RE.match(line)
    assert match, line
    assert HIST_RE.match(hist), hist
    data = _load(tmp_path / "salida" / f"{INE}.json")
    resumen = data["resumen"]
    assert int(match["n"]) == resumen["indicios"]
    assert int(match["con"]) == resumen["con_eje"]
    assert int(match["sin"]) == sum(resumen["sin_eje"].values())
    assert match["motivos"] == ", ".join(f"{k}={v}" for k, v in sorted(resumen["sin_eje"].items()))
    assert int(match["t"]) == resumen["tramos"] and int(match["mc"]) == resumen["muy_cortos"]
    counts = [int(v.rsplit("=", 1)[1]) for v in hist.split("tramo: ", 1)[1].split()]
    assert sum(counts) == resumen["tramos"]


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca6_pasada_real_del_ambito(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CA6. Dados los 7 municipios del ámbito, cuando se ejecuta el comando, entonces imprime
    por municipio cuántos indicios se ordenan, cuántos quedan sin eje (por motivo), cuántos
    tramos salen, cuántos son `muy_corto` y la distribución de longitudes; y esa medición sobre
    datos reales (incluido `70c67d8a76453f80`, que debe salir como pocos tramos ordenados y no
    27 trozos) se anota en el ADR para justificar los umbrales. [integración: la pasada real
    es local, con la caché cruda]

    En local (pendiente-local), tras `vias-pecuarias-municipios --sin-red` y `discrepancias
    --ambito`: `uv run pytest -m "acceptance and integration" tests/acceptance/
    test_historia_458.py -k ca6 -s`; se anota la salida en el ADR 0091 («Pasada real»)."""
    interno = ROOT / "data" / "derived" / "discrepancias" / "interno"
    raw = ROOT / "data" / "raw"
    if not (interno / f"{INE}.geojson").exists():
        pytest.skip("pendiente-local: falta data/derived/discrepancias/interno")
    argv = ["tramos-indicio", "--ambito", "--entrada", str(interno), "--cache", str(raw)]
    code, out, err = _run([*argv, "--salida", str(tmp_path)], capsys)
    print(out)
    print(err)
    assert code == 0, err
    lines = out.strip().splitlines()
    assert sum(1 for line in lines if LINE_RE.match(line)) == 7
    assert sum(1 for line in lines if HIST_RE.match(line)) == 7
    data = _load(tmp_path / f"{INE}.json")
    # `70c67d8a76453f80` es el id **público** del indicio; el informe interno usa el `record_id`
    # (como en el CA7 de #414): se casan con `public_indicio_id`.
    [mesa_id] = [
        r.record_id
        for r in GeoJsonDiscrepancyReportReader(interno).get_report(INE).records
        if public_indicio_id(r.discrepancy) == "70c67d8a76453f80"
    ]
    [mesa] = [i for i in data["indicios"] if i["indicio"] == mesa_id]
    print("70c67d8a76453f80:", len(mesa["trozos"]), "trozos ->", len(mesa["tramos"]), "tramos")
    assert mesa["via"] == MESA_ROUTE and mesa["motivo"] is None
    # Pasada real del 2026-12-01 (ADR 0091): 27 trozos -> 16 tramos con huecos reales de cientos de
    # metros; el fundador aceptó ese resultado y el criterio pasa a «menos tramos que trozos».
    assert 0 < len(mesa["tramos"]) < len(mesa["trozos"])


# --- CA7 ---------------------------------------------------------------------------------


def test_ca7_contenido_interno_geometria_del_eje_y_reproducible(
    scenario: esc.Escenario,
    result: dict[str, Any],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA7. Dado el fichero escrito, cuando se inspecciona, entonces no contiene propietarios,
    referencias catastrales, `trail_id` de Catastro ni identificadores de parcela; solo
    `record_id`, ids de vía (`vp-…`), km, municipios, tipo y la geometría de cada tramo
    **tomada del eje de la vía** (derivado de la IDEM, CC BY 4.0; nunca la zona del informe ni
    nada de Catastro); es reproducible byte a byte (sin fecha de generación) y va a
    `data/derived/…/interno/` (nunca a `site/`)."""
    text = Path(result["_ruta"]).read_text("utf-8")
    for value in _strings(json.loads(text)):
        assert not re.search(r"\b\d{5}[A-Z]\d{8}", value)
        assert not re.search(r"(?i)propietari|titular|parcela|refcat|catastr", value)
    assert result["uso"] == "solo_uso_interno"
    assert {p["licencia"] for p in result["procedencia_vias"]} == {"CC BY 4.0 Comunidad de Madrid"}
    assert "2026-12-01" not in text.replace(result["procedencia_vias"][0]["fecha_descarga"], "")
    # La geometría de cada tramo está sobre el eje de su vía (no es la zona del informe).
    axis = scenario.axis.line
    mesa = _by_route(result, MESA_ROUTE, "SOLAPE")
    for tramo in mesa["tramos"]:
        for point in tramo["geometria"]:
            assert _point_line_distance(tuple(point), axis) < 0.02
        length = LineString(tramo["geometria"]).length
        assert length == pytest.approx(tramo["longitud_m"], abs=0.1)
    # Reproducible byte a byte.
    code, _, _ = _run(_args(scenario, tmp_path / "otra"), capsys)
    assert code == 0
    assert (tmp_path / "otra" / f"{INE}.json").read_bytes() == text.encode("utf-8")
    # Destino por defecto interno y nunca bajo site/.
    defaults = main._build_parser().parse_args(["tramos-indicio", "--ambito"])
    assert defaults.salida == Path("data/derived/tramos_indicio/interno")
    assert not any((ROOT / "site").rglob("*tramos_indicio*"))
    # Última barrera del escritor: un texto con forma de referencia catastral no se escribe.
    report = st.MunicipalIndicioStretchReport(INE, "28043A99109001", (), (), ())
    with pytest.raises(IndicioStretchFileError):
        report_to_json_text(report)


# --- CA8 ---------------------------------------------------------------------------------


def test_ca8_sin_informe_fichero_roto_y_sin_municipio(
    scenario: esc.Escenario, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. Dado un municipio sin informe de discrepancias, sin capa de vías o con un fichero
    roto, cuando se ejecuta, entonces «sin informe» no es fallo y no escribe; el resto falla ese
    municipio con `FALLO <ine>: …` (el lote sigue y sale con 1); sin `--municipio` ni
    `--ambito` sale con 1."""
    entrada = tmp_path / "entrada"
    entrada.mkdir()
    (entrada / f"{INE}.geojson").write_bytes((scenario.interno / f"{INE}.geojson").read_bytes())
    (entrada / "28052.geojson").write_text("{roto", "utf-8")
    salida = tmp_path / "salida"
    code, out, err = _run(_args(scenario, salida, "28052", "28180", INE, entrada=entrada), capsys)
    assert code == 1
    assert "FALLO 28052: " in err
    assert "28180: sin informe de discrepancias; no se escribe fichero" in out
    assert f"{INE}: " in out  # el lote sigue
    assert sorted(p.name for p in salida.iterdir()) == [f"{INE}.json"]
    # Sin capa de vías (caché cruda vacía) y con indicios sobre vías: falla y no escribe.
    empty = replace(scenario, raw=tmp_path / "vacia")
    code, _, err = _run(_args(empty, tmp_path / "sin-capa"), capsys)
    assert code == 1 and f"FALLO {INE}: " in err
    assert not (tmp_path / "sin-capa" / f"{INE}.json").exists()
    # Sin --municipio ni --ambito.
    code, _, err = _run(["tramos-indicio"], capsys)
    assert code == 1 and "--ambito" in err


# --- CA9 ---------------------------------------------------------------------------------

# Oráculo del Bloque 0 (ADR 0091, «Medición»): por CD_VP, el detalle si no hay eje o la
# razón longitud_eje_m / NM_LONG (NM_LONG es el perímetro del polígono: ≈ 0,5 es lo normal).
BLOQUE0_SIN_EJE_V1 = {
    "2801305": "ramificado",
    "2801309": "partes_no_encadenables",
    "2804301": "ramificado",
    "2805204": "ramificado",
    "2805205": "partes_no_encadenables",
    "281470B": "partes_no_encadenables",
    "2817301": "ramificado",
    "2818003,2": "ramificado",
}
# Desde #904 (ADR 0160) ninguno de los 8 queda sin eje: (razón del eje principal, ramales,
# partes).
BLOQUE0_EJES_SECUNDARIOS = {
    "2801305": (0.332, 4, 1),
    "2801309": (0.179, 0, 2),
    "2804301": (0.492, 1, 0),
    "2805204": (0.271, 1, 1),
    "2805205": (0.469, 0, 1),
    "281470B": (0.375, 0, 1),
    "2817301": (0.438, 7, 0),
    "2818003,2": (0.483, 1, 0),
}
BLOQUE0_RAZON = {
    "2801301": 0.498,
    "2801302": 0.496,
    "2801303": 0.504,
    "2801304": 0.476,
    "2801306": 0.500,
    "2801307": 0.498,
    "2801308": 0.506,
    "280130A": 0.421,
    "280130B": 0.389,
    "280130C": 0.477,
    "280130D": 0.206,
    "280130E": 0.457,
    "280130F": 0.408,
    "2801310": 0.494,
    "2801311": 0.497,
    "2801312": 0.497,
    "2801313": 0.498,
    "2804005": 0.498,
    "2804009": 0.496,
    "2804302": 0.499,
    "2804303": 0.505,
    "2804304": 0.495,
    "2804305": 0.477,
    "2804306": 0.492,
    "2804307": 0.490,
    "2804308": 0.473,
    "2804309": 0.495,
    "280430A": 0.460,
    "280430B": 0.461,
    "280430C": 0.441,
    "280430D": 0.411,
    "280430E": 0.398,
    "2804310": 0.495,
    "2805201,1": 0.497,
    "2805201,2": 0.495,
    "2805202": 0.498,
    "2805203,1": 0.500,
    "2805203,2": 0.498,
    "2805206": 0.522,
    "2805207": 0.498,
    "2805208": 0.494,
    "2805209": 0.498,
    "280520A": 0.464,
    "280520B": 0.248,
    "280520C": 0.414,
    "280520D": 0.450,
    "2805210": 0.495,
    "2806002": 0.498,
    "2809109": 0.499,
    "2811010": 0.493,
    "2813201": 0.496,
    "2813203": 0.486,
    "2814601": 0.499,
    "2814701": 0.498,
    "2817001": 0.494,
    "2817002": 0.471,
    "2818001": 0.496,
    "2818002": 0.499,
    "2818003,1": 0.494,
}


@functools.cache
def bloque0(cache_dir: str) -> dict[str, tuple[LivestockTrail, sa.StripAxis | sa.AxisFailure]]:
    layers = prepare_cache(Path(cache_dir), date(2026, 12, 1))
    elements: dict[str, LivestockTrail] = {}
    for item in layers:
        for piece in item.trails:
            elements.setdefault(piece.source.trail_code, piece.source)
    skeleton = ShapelyStripSkeleton()
    found: dict[str, tuple[LivestockTrail, sa.StripAxis | sa.AxisFailure]] = {}
    for code, source in sorted(elements.items()):
        parts: list[tuple[Any, Any]] = []
        for ring in source.geometry.rings:
            try:
                parts.append((ring, skeleton.skeleton(ring, sa.AXIS_DENSIFY_STEP_M)))
            except StripSkeletonUnavailableError:
                parts.append((ring, None))
        found[code] = (source, sa.strip_axis(route_id(code), source.length_m, parts))
    return found


def test_ca9_oraculo_del_eje_de_las_7_fixtures_reales(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """CA9 (arquitecto). Dadas las 7 respuestas reales de la IDEM grabadas en
    `tests/fixtures/livestock_trails/wfs_getfeature_bbox_municipio_<ine>.xml`, cuando se
    calcula el eje de cada elemento con el código de producción (adapter de Voronoi + dominio;
    Bloque 0), entonces un test fija el oráculo: cuántos elementos tienen eje y cuántos no, por
    motivo y detalle, y para cada elemento con eje la razón `longitud_eje_m / NM_LONG`; el mismo
    cuadro va al ADR. Incluye el caso no trivial **Vereda de la Mesa (`2804303`, dos partes)**,
    con su resultado explícito (encadenada con su hueco medido, o el motivo)."""
    found = bloque0(str(tmp_path_factory.mktemp("bloque0")))
    assert len(found) == 67
    failures = {c: a.detail for c, (_, a) in found.items() if isinstance(a, sa.AxisFailure)}
    assert failures == {}  # #904: los 8 de `BLOQUE0_SIN_EJE_V1` tienen ejes secundarios
    secondary = {
        code: axis
        for code, (_, axis) in found.items()
        if isinstance(axis, sa.StripAxis) and axis.secondary
    }
    assert secondary.keys() == BLOQUE0_SIN_EJE_V1.keys() == BLOQUE0_EJES_SECUNDARIOS.keys()
    for code, axis in secondary.items():
        ratio, ramales, partes = BLOQUE0_EJES_SECUNDARIOS[code]
        kinds = [s.kind for s in axis.secondary]
        assert (kinds.count("ramal"), kinds.count("parte")) == (ramales, partes), code
        assert axis.length_m / found[code][0].length_m == pytest.approx(ratio, abs=0.002), code
    ratios = {
        code: round(axis.length_m / source.length_m, 3)
        for code, (source, axis) in found.items()
        if isinstance(axis, sa.StripAxis) and not axis.secondary
    }
    assert ratios.keys() == BLOQUE0_RAZON.keys()
    for code, ratio in ratios.items():
        assert ratio == pytest.approx(BLOQUE0_RAZON[code], abs=0.002), code
    vias = [
        c for c, (s, _) in found.items() if LIVESTOCK_TRAIL_TYPE_ROLE.get(s.trail_type) == "via"
    ]
    # 52 con #477: `Colada-Abrevadero` (28132) pasa a ser `via`.
    assert len(vias) == 52 and sum(1 for c in vias if c in secondary) == 8
    # Vereda de la Mesa: dos partes encadenadas con un hueco de 139,5 m.
    source, mesa = found["2804303"]
    assert isinstance(mesa, sa.StripAxis)
    assert len(source.geometry.rings) == 2
    assert (mesa.parts_used, mesa.parts_discarded) == (2, 0)
    assert [round(g, 1) for g in mesa.gaps_m] == [139.5]
    assert mesa.line[0][0] < mesa.line[-1][0]  # km 0 al oeste


# --- CA10 --------------------------------------------------------------------------------


def _single(rings: list[Any], zone: Any, kind: Any = "AUSENTE_EN_FUENTE") -> st.IndicioStretches:
    uc, _ = syn.use_case(
        syn.report(syn.record("a" * 16, zone, "2804399", kind=kind)),
        syn.FakeLayers(syn.layer(syn.trail("2804399", rings))),
    )
    report = uc.execute(syn.INE)
    assert report is not None
    [indicio] = report.indicios
    return indicio


def _y_ring() -> Any:
    centre = (syn.X + 600.0, syn.Y)
    arms = [
        LineString([(syn.X, syn.Y), centre]),
        LineString([centre, (syn.X + 1100.0, syn.Y + 500.0)]),
        LineString([centre, (syn.X + 1100.0, syn.Y - 500.0)]),
    ]
    union = shapely.union_all([arm.buffer(10.0, cap_style="flat") for arm in arms])
    assert isinstance(union, Polygon)
    return tuple((round(x, 2), round(y, 2)) for x, y in union.exterior.coords)


def test_ca10_franjas_sinteticas(tmp_path: Path) -> None:
    """CA10 (arquitecto). Dadas franjas sintéticas en EPSG:25830 con coordenadas reales
    (X ≈ 460 000), cuando se calcula el eje y se proyectan los trozos, entonces: una franja en
    L da un solo tramo continuo sin salto en el codo; un indicio `AUSENTE_EN_FUENTE`
    (pseudo-eje del anillo entero, que da la vuelta a la franja) da **un** tramo que cubre la
    vía, aunque el anillo arranque a mitad; un `SOLAPE` con sus dos líneas de borde da tramos
    únicos (no dos por borde); una franja en Y da `sin_eje_no_ordenable` con detalle
    `ramificado`; dos partes separadas por un hueco menor que `AXIS_PART_MAX_GAP_M` se
    encadenan y con un hueco mayor dan `partes_no_encadenables`; un trozo lejos del eje queda
    sin tramo con motivo `fuera_del_eje`."""
    x, y = syn.X, syn.Y
    # L: 800 m al este y 600 m al norte; el indicio es el eje entero.
    l_axis = ((x, y), (x + 800.0, y), (x + 800.0, y + 600.0))
    l_ring = syn.strip_along(l_axis, 10.0)
    l_case = _single([l_ring], syn.lines(l_axis))
    [l_stretch] = l_case.stretches
    assert l_stretch.km_start < 15.0 and l_stretch.length_m > 1370.0

    # AUSENTE: la zona es la franja entera; su anillo arranca a mitad del lado largo.
    straight = syn.strip_along(((x, y), (x + 1000.0, y), (x + 2000.0, y)), 10.0)
    rotated = syn.rotate_ring(straight, 1)
    assert rotated[0] == (x + 1000.0, y - 10.0)
    from parcel_intel.domain.geometry import Geometry

    absent = _single([straight], Geometry((rotated,), 25830))
    [whole] = absent.stretches
    assert whole.km_start < 15.0 and whole.km_end > 1985.0

    # SOLAPE: las dos líneas de borde (a ± 5 m del eje) de un tramo de 600 m.
    borders = syn.lines(
        ((x + 200.0, y - 5.0), (x + 800.0, y - 5.0)),
        ((x + 200.0, y + 5.0), (x + 800.0, y + 5.0)),
    )
    overlap = _single([straight], borders, kind="SOLAPE")
    [unique] = overlap.stretches
    # El km 0 está en el extremo del eje, que acaba en la esquina de la tapa oeste (la rama
    # terminal que se conserva): unos metros más que los 200 m desde la tapa.
    assert unique.km_start == pytest.approx(200.0, abs=5.0)
    assert unique.length_m == pytest.approx(600.0, abs=1.0)
    assert [p.stretch_id for p in overlap.pieces] == [unique.stretch_id] * 2

    # Y: ramificada. Desde #904 (ADR 0160) tiene un ramal (el tronco) y el indicio es un tramo.
    y_case = _single([_y_ring()], syn.lines(((x + 10.0, y), (x + 500.0, y))))
    assert (y_case.no_axis_reason, y_case.no_axis_detail) == (None, None)
    assert [s.axis for s in y_case.stretches] == [1]

    # Dos partes: hueco de 200 m (se encadenan) y de 300 m (no).
    first = syn.strip_along(((x, y), (x + 800.0, y)), 10.0)
    near = syn.strip_along(((x + 1000.0, y), (x + 1800.0, y)), 10.0)
    far = syn.strip_along(((x + 1100.0, y), (x + 1900.0, y)), 10.0)
    zone = syn.lines(((x + 100.0, y), (x + 700.0, y)))
    chained = _single([first, near], zone)
    assert chained.no_axis_reason is None and len(chained.stretches) == 1
    unchained = _single([first, far], zone)
    # Desde #904 (ADR 0160): un eje por grupo; el indicio va sobre el principal.
    assert (unchained.no_axis_reason, unchained.no_axis_detail) == (None, None)
    assert [s.axis for s in unchained.stretches] == [0]
    assert sa.AXIS_PART_MAX_GAP_M == 250.0

    # Un trozo lejos del eje (a 200 m) queda sin tramo con `fuera_del_eje`.
    far_piece = _single(
        [straight],
        syn.lines(
            ((x + 100.0, y), (x + 400.0, y)), ((x + 100.0, y + 200.0), (x + 400.0, y + 200.0))
        ),
    )
    assert len(far_piece.stretches) == 1
    assert far_piece.pieces[1].stretch_id is None
    assert far_piece.pieces[1].reason == "fuera_del_eje"


# --- CA11 --------------------------------------------------------------------------------


def test_ca11_determinista_ids_locales_y_forma_del_id(
    scenario: esc.Escenario,
    result: dict[str, Any],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA11 (arquitecto). Dada la misma entrada, cuando se ejecuta dos veces, entonces el
    fichero es idéntico byte a byte; dado un cambio en la zona de un indicio (otro
    `record_id`), entonces solo cambian los ids de sus tramos; y el id de tramo tiene la forma
    `ti-<16 hex>`, distinta de un `record_id` y de un `vp-…`."""
    first = Path(result["_ruta"]).read_bytes()
    code, _, _ = _run(_args(scenario, tmp_path / "otra"), capsys)
    assert code == 0
    assert (tmp_path / "otra" / f"{INE}.json").read_bytes() == first

    # Cambia la zona (y el record_id) del SOLAPE de la Vereda de la Mesa: quita su último trozo.
    internal = _internal_report(scenario)
    [target] = [r for r in internal.records if r.discrepancy.kind == "SOLAPE"]
    zone = target.discrepancy.zone
    assert not isinstance(zone, Exception)
    from parcel_intel.domain.geometry import MultiLineGeometry

    assert isinstance(zone, MultiLineGeometry)
    changed_zone = MultiLineGeometry(zone.lines[:-1], zone.srid)
    changed = replace(
        target,
        record_id="f" * 16,
        discrepancy=replace(target.discrepancy, zone=changed_zone),
    )
    records = tuple(changed if r is target else r for r in internal.records)
    entrada = tmp_path / "cambiada"
    GeoJsonDiscrepancyWriter(entrada, publishable=False).write(replace(internal, records=records))
    code, _, _ = _run(_args(scenario, tmp_path / "despues", entrada=entrada), capsys)
    assert code == 0
    before = {i["indicio"]: [t["id"] for t in i["tramos"]] for i in result["indicios"]}
    after = _load(tmp_path / "despues" / f"{INE}.json")
    after_ids = {i["indicio"]: [t["id"] for t in i["tramos"]] for i in after["indicios"]}
    assert set(before) - set(after_ids) == {target.record_id}
    assert set(after_ids) - set(before) == {"f" * 16}
    for record_id, ids in before.items():
        if record_id != target.record_id:
            assert after_ids[record_id] == ids
    assert set(after_ids["f" * 16]).isdisjoint(before[target.record_id])

    # Forma del id.
    all_ids = [t["id"] for i in result["indicios"] for t in i["tramos"]]
    assert all_ids and all(st.STRETCH_ID_RE.fullmatch(i) for i in all_ids)
    record_ids = {i["indicio"] for i in result["indicios"]}
    for stretch in all_ids:
        assert stretch not in record_ids and not stretch.startswith("vp-")
        assert not re.fullmatch(r"[0-9a-f]{16}", stretch)
    assert len(set(all_ids)) == len(all_ids)


def test_ca11_id_con_extremos_a_metro_entero() -> None:
    """CA11 (regla del id). El id usa `floor(x + 0,5)` de cada extremo: 10,5 y 11,49 dan 11."""
    base = st.stretch_id("a" * 16, "vp-2804303", 10.5, 100.0)
    assert st.stretch_id("a" * 16, "vp-2804303", 11.49, 100.0) == base
    assert st.stretch_id("a" * 16, "vp-2804303", 10.49, 100.0) != base
    expected = hashlib.sha256(b"tramos_indicio@1|" + b"a" * 16 + b"|vp-2804303|11|100").hexdigest()
    assert base == "ti-" + expected[:16]


# --- CA12 --------------------------------------------------------------------------------


def test_ca12_pieza_que_no_casa_o_cache_que_falta(
    scenario: esc.Escenario, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA12 (arquitecto). Dado un informe cuyo `trail_id` sujeto de vía pecuaria no está entre
    los ids de pieza que da la caché cruda para ese municipio, o una caché de vías pecuarias que
    falta para algún municipio del ámbito, cuando se ejecuta, entonces ese municipio sale
    `FALLO <ine>: …` con la pista (`vuelve a ejecutar vias-pecuarias-municipios y
    discrepancias`), sin escribir; un municipio sin indicios sobre vías pecuarias no necesita
    la caché y se escribe igual."""
    hint = "vuelve a ejecutar vias-pecuarias-municipios y discrepancias"
    internal = _internal_report(scenario)
    # 1) Un trail_id que la caché no da.
    first = internal.records[0]
    bad = replace(
        first,
        discrepancy=replace(
            first.discrepancy,
            subject=replace(first.discrepancy.subject, trail_id="2804399"),
        ),
        trails=(replace(first.trails[0], trail_id="2804399"), *first.trails[1:]),
    )
    entrada = tmp_path / "otra-pieza"
    GeoJsonDiscrepancyWriter(entrada, publishable=False).write(
        replace(internal, records=(bad, *internal.records[1:]))
    )
    reread = GeoJsonDiscrepancyReportReader(entrada).get_report(INE)
    assert {r.discrepancy.subject.trail_id for r in reread.records} >= {"2804399"}
    code, _, err = _run(_args(scenario, tmp_path / "s1", entrada=entrada), capsys)
    assert code == 1 and f"FALLO {INE}: " in err and hint in err
    assert "2804399" not in err
    assert not (tmp_path / "s1" / f"{INE}.json").exists()

    # 2) Falta la caché de un municipio del ámbito (Valdelaguna): falla y no escribe.
    raw = tmp_path / "raw"
    for path in scenario.raw.rglob("*"):
        if path.is_file():
            target = raw / path.relative_to(scenario.raw)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(path.read_bytes())
    [valdelaguna] = [b for b in municipal_boundaries() if b.ine_code == "28157"]
    minx, miny, maxx, maxy = bbox_with_margin(valdelaguna.geometry, 2.0)
    bbox = f"{minx},{miny},{maxx},{maxy},EPSG:25830"
    removed = 0
    for meta in list(raw.rglob("*.json")):
        if json.loads(meta.read_text("utf-8"))["params"].get("bbox") == bbox:
            meta.unlink()
            meta.with_suffix(".body").unlink()
            removed += 1
    assert removed == 1
    without_cache = replace(scenario, raw=raw)
    code, _, err = _run(_args(without_cache, tmp_path / "s2"), capsys)
    assert code == 1 and f"FALLO {INE}: " in err and hint in err
    assert not (tmp_path / "s2" / f"{INE}.json").exists()

    # 3) Sin indicios sobre vías pecuarias: no lee la caché y escribe igual.
    only_other = tuple(
        replace(
            r,
            trails=(replace(r.trails[0], source="ign_red_transporte"), *r.trails[1:]),
            discrepancy=replace(
                r.discrepancy,
                subject=replace(
                    r.discrepancy.subject,
                    source=replace(r.discrepancy.subject.source, kind="ign_red_transporte"),
                ),
                counterpart_source=replace(
                    r.discrepancy.counterpart_source, kind="via_pecuaria_oficial"
                ),
            ),
        )
        for r in internal.records[:2]
    )
    entrada = tmp_path / "sin-vias"
    GeoJsonDiscrepancyWriter(entrada, publishable=False).write(
        replace(internal, records=only_other)
    )
    empty = replace(scenario, raw=tmp_path / "cache-vacia")
    code, out, err = _run(_args(empty, tmp_path / "s3", entrada=entrada), capsys)
    assert code == 0, err
    data = _load(tmp_path / "s3" / f"{INE}.json")
    assert data["indicios"] and all(
        i["motivo"] == "sin_eje_via_no_pecuaria" for i in data["indicios"]
    )

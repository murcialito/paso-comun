"""Historia #414: marca interna de «zona edificada» por trozo de indicio (construcciones de
Catastro). ADR 0084 (el «ADR de #414»).

Todo es sintético salvo CA7 (caché real de Colmenar, local) y CA8 (`REGISTRY.md`). El
escenario de la CLI usa la rejilla real de #37 sobre el límite del IGN de la fixture
`caminos/ign_au_ambito_7_municipios.xml` (teselas A y B de `generate_catastro`) y escribe el
informe interno de discrepancias con el escritor real (productor → consumidor, lección de
#160); `zona-edificada --sin-red` lee después la misma caché cruda.

Distancia: los criterios se escribieron con 10 m; el fundador la subió a 25 m el 2026-11-30
tras pasar CA7 en local (PR #433; método `zona_edificada@2`, ADR 0084 §6). Los docstrings de CA1,
CA6, CA11 y CA12 ya dicen 25 m (la issue lleva la misma enmienda) y CA9 explica sus longitudes.
"""

import ast
import hashlib
import json
from collections.abc import Iterator, Sequence
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import requests

from parcel_intel.adapters.catastro.area_adapter import CATASTRO_WFS_TILE_SIDE_M
from parcel_intel.adapters.catastro.client import WFS_BUILDING_URL, wfs_getfeature_params
from parcel_intel.adapters.discrepancy_files import (
    GeoJsonDiscrepancyReportReader,
    GeoJsonDiscrepancyWriter,
)
from parcel_intel.adapters.ign_admin_units import IgnAdministrativeUnitsAdapter
from parcel_intel.adapters.raw_cache.cache import HttpGet, canonical_url
from parcel_intel.application.assess_built_zones import AssessBuiltZonesUseCase
from parcel_intel.cli import main
from parcel_intel.domain.built_zone import (
    BUILT_ZONE_COMPLETENESS_NOTE,
    BUILT_ZONE_DISTANCE_M,
    BUILT_ZONE_METHOD,
    BUILT_ZONE_MIN_RUN_M,
    BUILT_ZONE_STEP_M,
    BUILT_ZONE_THRESHOLDS_NOTE,
    BuiltZoneAssessment,
    ConstructionFootprint,
    ConstructionsInArea,
    MunicipalBuiltZoneReport,
    assess_indicio,
    index_footprints,
)
from parcel_intel.domain.convergence import image_axis
from parcel_intel.domain.discrepancy import Discrepancy, SourceRef, TrailRef
from parcel_intel.domain.discrepancy_criterion import CRITERION, SourceKind
from parcel_intel.domain.discrepancy_policy import redact_for_publication
from parcel_intel.domain.discrepancy_report import (
    DiscrepancyRecord,
    MunicipalDiscrepancyReport,
    TrailEvidence,
)
from parcel_intel.domain.geometry import (
    BBox,
    Geometry,
    Line,
    MultiLineGeometry,
    TrailShape,
    municipality_tiles,
    shape_bbox,
)
from parcel_intel.domain.indicio_pieces import indicio_pieces
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.published_discrepancy import public_indicio_id
from parcel_intel.ports.errors import CadastralServiceError
from tests.cut_signal_support import Boundaries, ReportSource
from tests.fixtures import generate_catastro
from tests.municipal_layer_fixtures import IGN_FIXTURE

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
CATASTRO_FIXTURES = ROOT / "tests" / "fixtures" / "catastro"
REGISTRY = ROOT / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
INE = "28043"
TODAY = date(2026, 11, 30)
X, Y = 460000.0, 4436000.0  # origen de los casos de dominio (lejos de cualquier borde)

I1 = "a1a1a1a1a1a1a1a1"  # indicio junto a edificios (teselas A y B)
I2 = "b2b2b2b2b2b2b2b2"  # indicio rural con dos rachas cortas (tesela A)
I3 = "c3c3c3c3c3c3c3c3"  # indicio no publicable (sujeto Catastro): no se evalúa
TILE_A = generate_catastro.ZONA_TILE_A
TILE_B = generate_catastro.ZONA_TILE_B
CENTINELAS = (
    generate_catastro.ZONA_CENTINELA,
    *(
        item.reference
        for item in (
            generate_catastro.ZONA_E1,
            generate_catastro.ZONA_E2,
            generate_catastro.ZONA_E3,
            generate_catastro.ZONA_O1,
            generate_catastro.ZONA_O2,
        )
    ),
    "ES.SDGC.BU",
)


# --- Utilidades de dominio --------------------------------------------------------------


def rect(x0: float, y0: float, x1: float, y1: float) -> Geometry:
    return Geometry(rings=(((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)),), srid=25830)


def building(*rings: Geometry, kind: Any = "edificio") -> ConstructionFootprint:
    return ConstructionFootprint(
        kind, Geometry(tuple(ring for g in rings for ring in g.rings), 25830)
    )


def assess(
    pieces: Sequence[Line],
    footprints: Sequence[ConstructionFootprint],
    unavailable: Sequence[str | None] | None = None,
    loops: bool = False,
) -> tuple[BuiltZoneAssessment, ...]:
    return assess_indicio(
        pieces,
        index_footprints(footprints),
        unavailable if unavailable is not None else [None] * len(pieces),
        loops=loops,
    )


def horizontal(x0: float, x1: float, y: float = Y) -> Line:
    return ((x0, y), (x1, y))


def strip_marks(*footprints: ConstructionFootprint) -> list[str]:
    """Franja de 400 × 20 m (anillo antihorario que arranca en la esquina oeste): marcas de
    sus trozos, medidos sobre el pseudo-eje (`indicio_pieces`) como en el caso de uso."""
    strip = rect(X, Y, X + 400.0, Y + 20.0)
    pieces = indicio_pieces(strip)
    return [a.mark for a in assess(pieces, footprints, loops=True)]


# --- Utilidades de la CLI ----------------------------------------------------------------


def _source(kind: SourceKind) -> SourceRef:
    return SourceRef(
        kind, Provenance(kind, f"https://example.invalid/{kind}", date(2026, 11, 26)), None
    )


def _record(record_id: str, shape: TrailShape, kind: SourceKind = "via_pecuaria_oficial") -> Any:
    subject = TrailRef(f"T-{record_id[:4]}", _source(kind))
    discrepancy = Discrepancy(
        "AUSENTE_EN_FUENTE", shape, subject, _source("ign_red_transporte"), (), 0.5, (), CRITERION
    )
    evidence = TrailEvidence(subject.trail_id, kind, subject.source.provenance, None, shape)
    return DiscrepancyRecord(record_id, discrepancy, (evidence,), False)


def _line(*points: tuple[float, float]) -> MultiLineGeometry:
    return MultiLineGeometry((tuple(points),), 25830)


def _report(*records: DiscrepancyRecord) -> MunicipalDiscrepancyReport:
    return MunicipalDiscrepancyReport(INE, "discrepancia_trazados@3", (), records, False, "Sint")


def scenario_report() -> MunicipalDiscrepancyReport:
    return _report(
        _record(I1, _line((450300.0, 4435600.0), (451500.0, 4435600.0))),
        _record(I2, _line((450300.0, 4435900.0), (451000.0, 4435900.0))),
        _record(I3, _line((450300.0, 4436000.0), (450900.0, 4436000.0)), kind="catastro_vt"),
    )


def write_reports(base: Path, report: MunicipalDiscrepancyReport | None = None) -> None:
    report = report or scenario_report()
    GeoJsonDiscrepancyWriter(base / "interno", publishable=False).write(report)
    GeoJsonDiscrepancyWriter(base / "publicable", publishable=True).write(
        redact_for_publication(report)
    )


def _fixture(name: str) -> bytes:
    return (CATASTRO_FIXTURES / name).read_bytes()


CONSTRUCTION_TYPES = ("bu:Building", "bu:OtherConstruction", "bu:BuildingPart")


def _bbox(params: dict[str, str]) -> BBox:
    values = [float(v) for v in params["bbox"].split(",")[:4]]
    return (values[0], values[1], values[2], values[3])


class CatastroHttp:
    """`HttpGet` de `wfsBU.aspx`: responde la fixture de cada (tesela, tipo). Una tesela fuera
    del escenario es un error del test (CA12)."""

    def __init__(self, tile_b_buildings: str = "wfsBU_zona_edificios_tesela_b.xml") -> None:
        self.responses = {
            (TILE_A, "bu:Building"): "wfsBU_zona_edificios_tesela_a.xml",
            (TILE_A, "bu:OtherConstruction"): "wfsBU_zona_otras_tesela_a.xml",
            # Con una parte de solo sótano junto a I2: no cuenta (decisión del fundador).
            (TILE_A, "bu:BuildingPart"): "wfsBU_zona_partes_tesela_a.xml",
            (TILE_B, "bu:Building"): tile_b_buildings,
            (TILE_B, "bu:OtherConstruction"): "wfsBU_zona_vacia.xml",
            (TILE_B, "bu:BuildingPart"): "wfsBU_zona_vacia.xml",
        }
        self.calls: list[tuple[BBox, str]] = []

    def __call__(self, url: str, params: dict[str, str]) -> bytes:
        assert url == WFS_BUILDING_URL, url
        key = (_bbox(params), params["typenames"])
        self.calls.append(key)
        assert key in self.responses, f"tesela no esperada: {key}"
        return _fixture(self.responses[key])


def ign_http(url: str, params: dict[str, str]) -> bytes:
    return IGN_FIXTURE.read_bytes()


def no_network(url: str, params: dict[str, str]) -> bytes:
    raise AssertionError(f"no debe llamarse a la red con --sin-red: {url}")


_REAL_BUILD = main.build_built_zone_use_case


def warm(base: Path, http: HttpGet) -> Any:
    """Ejecución con red (dobles): llena `base/raw` como lo haría una pasada real."""
    return _REAL_BUILD(
        base / "interno",
        base / "calentar",
        base / "raw",
        False,
        catastro_http_get=http,
        ign_http_get=ign_http,
        today=lambda: TODAY,
        sleep=lambda _s: None,
    ).execute(INE)


def run_cli(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    catastro: HttpGet = no_network,
    ign: HttpGet = no_network,
) -> tuple[int, str, str]:
    def build(entrada: Path, salida: Path, cache: Path, offline: bool) -> Any:
        return _REAL_BUILD(
            entrada,
            salida,
            cache,
            offline,
            catastro_http_get=catastro,
            ign_http_get=ign,
            today=lambda: TODAY,
            sleep=lambda _s: None,
        )

    monkeypatch.setattr(main, "build_built_zone_use_case", build)
    args = main._build_parser().parse_args(argv)
    code: int = args.func(args)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def cli_args(base: Path, *extra: str, entrada: Path | None = None) -> list[str]:
    return [
        "zona-edificada",
        "--municipio",
        INE,
        "--sin-red",
        "--entrada",
        str(entrada or base / "interno"),
        "--cache",
        str(base / "raw"),
        "--salida",
        str(base / "salida"),
        *extra,
    ]


def output(base: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((base / "salida" / f"{INE}.json").read_text("utf-8"))
    return data


def marks(data: dict[str, Any]) -> dict[tuple[str, int], str]:
    return {(t["indicio"], t["trozo"]): t["zona_edificada"] for t in data["trozos"]}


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


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _files(directory: Path) -> set[Path]:
    return {p for p in directory.rglob("*") if p.is_file()}


# --- CA1 ----------------------------------------------------------------------------------


def test_ca1_racha_continua_de_100_m_a_25_m_da_si() -> None:
    """CA1. Dado un trozo de indicio y las construcciones de Catastro de su entorno, cuando
    se calcula la marca, entonces `zona_edificada` es `si` si hay un tramo continuo de al menos
    100 m del trozo a menos de 25 m de alguna construcción, y `no` en otro caso.

    (El criterio decía 10 m; el fundador subió la distancia a 25 m el 2026-11-30 tras pasar CA7
    en local, comentario en la PR #433.)"""
    assert BUILT_ZONE_DISTANCE_M == 25.0
    piece = horizontal(X, X + 300.0)
    # Edificio que cruza el trozo (x 100..150): cerca de x 75 a 175, exactamente 100 m
    # (umbrales inclusivos; la frontera de distancia cae en x entero, los puntos medios en x,5).
    (exact,) = assess([piece], [building(rect(X + 100.0, Y - 5.0, X + 150.0, Y + 5.0))])
    assert exact.mark == "si"
    assert exact.longest_run_m == pytest.approx(100.0)
    # Un metro menos de construcción: 99 m continuos, `no`.
    (short,) = assess([piece], [building(rect(X + 100.0, Y - 5.0, X + 149.0, Y + 5.0))])
    assert short.mark == "no"
    assert short.longest_run_m == pytest.approx(99.0)
    # Edificio a 5 m del trozo y 150 m de frente: 150 + 2·√600 ≈ 199 m.
    (beside,) = assess([piece], [building(rect(X + 50.0, Y + 5.0, X + 200.0, Y + 20.0))])
    assert beside.mark == "si"
    assert beside.longest_run_m == pytest.approx(150.0 + 2 * 600**0.5, abs=1.0)
    # Una construcción a 25,5 m no cuenta; a 20 m (las traseras de chalés de CA7), sí.
    (far,) = assess([piece], [building(rect(X, Y + 25.5, X + 300.0, Y + 40.0))])
    (garden,) = assess([piece], [building(rect(X, Y + 20.0, X + 300.0, Y + 40.0))])
    assert garden.mark == "si"
    assert (far.mark, far.longest_run_m) == ("no", 0.0)
    # Sin construcciones, `no` con 0 m.
    (empty,) = assess([piece], [])
    assert (empty.mark, empty.longest_run_m) == ("no", 0.0)
    assert empty.length_m == pytest.approx(300.0)


# --- CA2 ----------------------------------------------------------------------------------


def test_ca2_la_longitud_es_continua_no_acumulada() -> None:
    """CA2. Dado un trozo con varios tramos cortos cercanos a construcciones que suman más de
    100 m pero ninguno llega a 100 m seguidos, entonces es `no` (la longitud es continua, no
    acumulada)."""
    piece = horizontal(X, X + 300.0)
    # Tres edificios de 40 m sobre el trozo: rachas de 90 m separadas 10 m (270 m en total).
    footprints = [
        building(rect(X + a, Y - 5.0, X + a + 40.0, Y + 5.0)) for a in (30.0, 130.0, 230.0)
    ]
    (result,) = assess([piece], footprints)
    assert result.mark == "no"
    assert result.longest_run_m == pytest.approx(90.0)
    # Con los huecos cerrados la misma longitud sí es continua.
    (joined,) = assess([piece], [building(rect(X + 20.0, Y - 5.0, X + 220.0, Y + 5.0))])
    assert joined.mark == "si"


# --- CA3 ----------------------------------------------------------------------------------


class _FailingTiles:
    """`ConstructionsInAreaPort` que falla en las teselas de `failing` y no devuelve nada en
    las demás."""

    def __init__(self, failing: set[BBox]) -> None:
        self._failing = failing
        self.requests: list[BBox] = []

    def get_constructions_in_bbox(self, bbox: BBox) -> ConstructionsInArea:
        self.requests.append(bbox)
        if bbox in self._failing:
            raise CadastralServiceError("tesela no cacheada y sin red: sintética")
        return ConstructionsInArea((), ())


class _Sink:
    def __init__(self) -> None:
        self.written: list[MunicipalBuiltZoneReport] = []

    def write(self, report: MunicipalBuiltZoneReport) -> None:
        self.written.append(report)


def test_ca3_tesela_sin_datos_da_sin_datos_nunca_no(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Dado un trozo en el que falta una tesela de construcciones en la caché
    (`--sin-red`) o la fuente falla, entonces la marca es `sin_datos` con su motivo, nunca
    `no`."""
    # La fuente falla: tesela B truncada (no se cachea). I1 la toca; I2 no.
    write_reports(tmp_path)
    online = warm(tmp_path, CatastroHttp(tile_b_buildings="wfsBU_zona_truncada.xml"))
    by_id = {(s.record_id, s.piece_index): s.assessment for s in online.stretches}
    assert by_id[(I1, 0)].mark == "sin_datos"
    assert by_id[(I1, 0)].longest_run_m is None
    assert "tesela de Catastro sin datos" in (by_id[(I1, 0)].reason or "")
    assert by_id[(I2, 0)].mark == "no"
    assert online.tiles_failed == 1

    # Falta la tesela en la caché (`--sin-red`): la misma marca, con el motivo de la caché.
    code, out, err = run_cli(monkeypatch, capsys, cli_args(tmp_path))
    assert code == 0, err
    data = output(tmp_path)
    assert marks(data)[(I1, 0)] == "sin_datos"
    (trozo,) = [t for t in data["trozos"] if t["indicio"] == I1]
    assert trozo["metros_continuos_max_m"] is None
    assert "sin red" in trozo["motivo"]
    assert data["teselas"] == {"pedidas": 2, "sin_datos": 1}
    assert f"aviso {INE}: 1 trozos sin_datos: tesela de Catastro sin datos" in err

    # En una cadena de trozos, un trozo sin datos deja toda la cadena sin datos.
    chained = assess(
        [horizontal(X, X + 50.0), horizontal(X + 50.0, X + 100.0)],
        [],
        unavailable=[None, "tesela de Catastro sin datos: sintética"],
    )
    assert [a.mark for a in chained] == ["sin_datos", "sin_datos"]


# --- CA4 ----------------------------------------------------------------------------------


def test_ca4_formato_del_informe_interno(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. (Precisado por el arquitecto: la marca va en un informe interno propio, ver
    Diseño §0.) Dado el informe interno de zona edificada
    (`data/derived/zona_edificada/interno/<ine>.json`), entonces cada trozo lleva
    `zona_edificada` (`si`/`no`/`sin_datos`), la distancia umbral y la longitud mínima usadas y
    los metros continuos máximos; ninguna referencia catastral, ninguna geometría de
    construcción y nada de titularidad."""
    write_reports(tmp_path)
    warm(tmp_path, CatastroHttp())
    code, _out, err = run_cli(monkeypatch, capsys, cli_args(tmp_path))
    assert code == 0, err
    data = output(tmp_path)
    assert set(data) == {
        "municipio",
        "metodo",
        "uso",
        "aviso",
        "umbrales",
        "informe_discrepancias",
        "procedencia_construcciones",
        "teselas",
        "resumen",
        "trozos",
    }
    assert data["uso"] == "solo_uso_interno"
    assert marks(data) == {(I1, 0): "si", (I2, 0): "no"}  # I3 no es publicable: no se evalúa
    for trozo in data["trozos"]:
        assert set(trozo) == {
            "indicio",
            "trozo",
            "longitud_m",
            "zona_edificada",
            "metros_continuos_max_m",
            "distancia_m",
            "longitud_minima_m",
            "motivo",
        }
        assert trozo["distancia_m"] == BUILT_ZONE_DISTANCE_M
        assert trozo["longitud_minima_m"] == BUILT_ZONE_MIN_RUN_M
        assert trozo["motivo"] is None
    by_id = {t["indicio"]: t for t in data["trozos"]}
    assert by_id[I1]["metros_continuos_max_m"] == pytest.approx(199.0, abs=1.0)
    assert by_id[I2]["metros_continuos_max_m"] == pytest.approx(89.0, abs=1.0)
    assert by_id[I1]["longitud_m"] == 1200.0
    assert data["resumen"] == {"si": 1, "no": 1, "sin_datos": 0}
    # Sin geometría, sin referencias, sin identificadores de construcción ni titularidad.
    text = (tmp_path / "salida" / f"{INE}.json").read_text("utf-8")
    for forbidden in (*CENTINELAS, "coordinates", "geometry", "titular", "propietari"):
        assert forbidden not in text
    for value in _strings(data):
        assert "Polygon" not in value


# --- CA5 ----------------------------------------------------------------------------------


def test_ca5_el_publicable_no_cambia(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Dado el informe publicable, entonces la marca NO aparece todavía (la publicación
    es otra historia); un test comprueba que el publicable no cambia."""
    write_reports(tmp_path)
    warm(tmp_path, CatastroHttp())
    reports = _files(tmp_path / "interno") | _files(tmp_path / "publicable")
    before = {path: _sha256(path) for path in reports}
    raw_before = _files(tmp_path / "raw")
    code, _out, err = run_cli(monkeypatch, capsys, cli_args(tmp_path))
    assert code == 0, err
    assert {path: _sha256(path) for path in reports} == before
    # El comando solo escribe en --salida (ni en los informes ni en la caché).
    assert _files(tmp_path / "interno") | _files(tmp_path / "publicable") == reports
    assert _files(tmp_path / "raw") == raw_before
    assert _files(tmp_path / "salida") == {tmp_path / "salida" / f"{INE}.json"}
    published = (tmp_path / "publicable" / f"{INE}.geojson").read_text("utf-8")
    assert "zona_edificada" not in published


# --- CA6 ----------------------------------------------------------------------------------


def test_ca6_determinista_sin_llm_y_umbrales_en_la_procedencia(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. El cálculo es determinista, sin LLM, y los umbrales (25 m, 100 m) son constantes
    con la nota «valores iniciales no validados» y se anotan en la procedencia del informe
    interno.

    (El criterio decía 10 m; 25 m desde la decisión del fundador del 2026-11-30, PR #433. El
    cambio sube el método a `zona_edificada@2`, ADR 0084 §6.)"""
    assert (BUILT_ZONE_DISTANCE_M, BUILT_ZONE_MIN_RUN_M) == (25.0, 100.0)
    assert BUILT_ZONE_THRESHOLDS_NOTE == "valores iniciales no validados"
    assert BUILT_ZONE_METHOD == "zona_edificada@2"
    write_reports(tmp_path)
    warm(tmp_path, CatastroHttp())
    run_cli(monkeypatch, capsys, cli_args(tmp_path))
    first = (tmp_path / "salida" / f"{INE}.json").read_bytes()
    run_cli(monkeypatch, capsys, cli_args(tmp_path))
    assert (tmp_path / "salida" / f"{INE}.json").read_bytes() == first
    data = json.loads(first)
    assert data["metodo"] == BUILT_ZONE_METHOD
    assert data["umbrales"] == {
        "distancia_m": 25.0,
        "longitud_minima_m": 100.0,
        "paso_m": BUILT_ZONE_STEP_M,
        "nota": "valores iniciales no validados",
    }
    fuentes = {p["fuente"] for p in data["procedencia_construcciones"]}
    assert fuentes == {
        "catastro_wfs_bu_edificios",
        "catastro_wfs_bu_otras_construcciones",
        "catastro_wfs_bu_partes_edificio",
    }
    assert all(
        p["completitud"] == BUILT_ZONE_COMPLETENESS_NOTE for p in data["procedencia_construcciones"]
    )
    assert all(
        p["redistribucion"] == "solo_uso_interno" for p in data["procedencia_construcciones"]
    )
    assert all(p["fecha_descarga"] == TODAY.isoformat() for p in data["procedencia_construcciones"])
    # Ningún módulo de la historia importa un LLM.
    src = ROOT / "src" / "parcel_intel"
    for path in (
        src / "domain" / "built_zone.py",
        src / "domain" / "indicio_pieces.py",
        src / "application" / "assess_built_zones.py",
        src / "adapters" / "catastro" / "construction_adapter.py",
        src / "adapters" / "built_zone_files" / "json_writer.py",
    ):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.ImportFrom | ast.Import):
                names = [node.module or ""] if isinstance(node, ast.ImportFrom) else []
                names += [alias.name for alias in node.names]
                assert not any("deepseek" in n or "llm" in n.lower() for n in names), path


# --- CA7 ----------------------------------------------------------------------------------

REAL_CACHE = ROOT / "data" / "raw"
REAL_INTERNAL = ROOT / "data" / "derived" / "discrepancias" / "interno"
REAL_PUBLIC_ID = "70c67d8a76453f80"


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca7_colmenar_real_tiene_trozos_si_y_no(tmp_path: Path) -> None:
    """CA7. [integración, local] Con la caché real de Colmenar, `70c67d8a76453f80` sale con
    algún trozo `si` y un trozo rural `no`. (`70c67d8a76453f80` es el id **público**: el test lo
    casa con `public_indicio_id(record.discrepancy)` sobre el informe interno. Marcas
    `integration` y `fuera_de_ci`; se salta con motivo si falta `data/raw/catastro` o el informe
    interno. Desde Actions no se llega a `ovc.catastro.meh.es`, lección de #37 y #209: lo pasa
    el fundador en local, `pendiente-local` en la PR.)"""
    if not (REAL_CACHE / "catastro").is_dir():
        pytest.skip("falta data/raw/catastro (caché real de Catastro)")
    if not (REAL_INTERNAL / f"{INE}.geojson").is_file():
        pytest.skip("falta data/derived/discrepancias/interno/28043.geojson")
    # Con red, para que la primera pasada llene la caché de construcciones (ovc.catastro.meh.es).
    use_case = main.build_built_zone_use_case(REAL_INTERNAL, tmp_path, REAL_CACHE, False)
    report = use_case.execute(INE)
    assert report is not None
    reader = GeoJsonDiscrepancyReportReader(REAL_INTERNAL)
    records = [
        r
        for r in reader.get_report(INE).records
        if public_indicio_id(r.discrepancy) == REAL_PUBLIC_ID
    ]
    assert records, f"el informe interno no tiene el indicio {REAL_PUBLIC_ID}"
    record_ids = {r.record_id for r in records}
    found = [s.assessment.mark for s in report.stretches if s.record_id in record_ids]
    assert "si" in found, found
    assert "no" in found, found


# --- CA8 ----------------------------------------------------------------------------------


def test_ca8_registry_seccion_de_construcciones_por_tesela() -> None:
    """CA8. [local] `REGISTRY.md` gana, **al final del fichero** (lección de #287), la sección
    «Catastro INSPIRE: construcciones por tesela (historia #414)» con lo que se comprueba en la
    primera ejecución real: que `wfsBU.aspx` acepta teselas de 900 m para `bu:Building` y
    `bu:OtherConstruction` (o el texto real de la excepción de área, lección de #217), que trae
    `numberMatched`/`numberReturned`, el mayor `numberMatched` de las teselas de Colmenar y si
    alguna sale truncada, el nombre local real de cada elemento y que, en una tesela urbana,
    todo `bu:BuildingPart` cae dentro de la huella de algún `bu:Building` (por qué se omiten las
    partes, Diseño §2). El desarrollador la deja escrita con estado `pendiente-local` y la lista
    de comprobaciones; el fundador la completa al pasar CA7."""
    text = REGISTRY.read_text("utf-8")
    heading = "## Catastro INSPIRE: construcciones por tesela (historia #414)"
    assert heading in text
    section = text[text.index(heading) :]
    following = section[len(heading) :].find("\n## ")
    if following != -1:
        section = section[: len(heading) + following]
    # Al final: después de todas las secciones que ya había al empezar la historia.
    assert text.index(heading) > text.index("## Hojas de renovación del Catastro")
    assert "`pendiente-local`" in section
    for check in (
        "900 m",
        "bu:Building",
        "bu:OtherConstruction",
        "numberMatched",
        "numberReturned",
        "truncad",
        "nombre local",
        "bu:BuildingPart",
        "excepción",
    ):
        assert check in section, check


# --- CA9 ----------------------------------------------------------------------------------


def test_ca9_franja_se_mide_sobre_el_pseudo_eje() -> None:
    """CA9. Dado un indicio cuya zona es una franja (vía pecuaria `AUSENTE_EN_FUENTE` o
    `DESPLAZAMIENTO`, `Geometry`), entonces sus trozos son los del pseudo-eje (`image_axis`,
    ADR 0054 §5) y la racha se mide a lo largo de él: un tramo construido de 120 m en mitad de
    la franja da `si`; uno de 30 m en mitad, `no`; uno de 30 m que llega a la tapa del extremo
    da `si` (el pseudo-eje la recorre de ida y vuelta: sesgo conservador, escrito en el ADR).
    Un trozo cerrado (primer punto = último) es circular: la racha puede cruzar su unión.

    (El criterio decía 60 m para los dos últimos casos, pensados con 10 m de distancia; con
    los 25 m de la decisión del fundador del 2026-11-30, PR #433, un tramo de 60 m en mitad ya
    da una racha de 110 m, así que el caso `no` usa 30 m: racha de 80 m.)"""
    strip = rect(X, Y, X + 400.0, Y + 20.0)
    assert indicio_pieces(strip) == image_axis(strip).lines
    assert strip_marks(building(rect(X + 140.0, Y + 2.0, X + 260.0, Y + 18.0))) == ["si"]
    assert strip_marks(building(rect(X + 185.0, Y + 2.0, X + 215.0, Y + 18.0))) == ["no"]
    assert strip_marks(building(rect(X + 370.0, Y + 2.0, X + 400.0, Y + 18.0))) == ["si"]
    # También en la tapa del arranque del anillo: la racha cruza la unión del pseudo-eje.
    assert strip_marks(building(rect(X, Y + 2.0, X + 30.0, Y + 18.0))) == ["si"]
    # Un trozo cerrado sobre sí mismo es circular: la racha cruza su unión.
    loop: Line = (
        (X + 60.0, Y),
        (X + 300.0, Y),
        (X + 300.0, Y + 1.0),
        (X, Y + 1.0),
        (X, Y),
        (X + 60.0, Y),
    )
    near_join = building(rect(X - 5.0, Y - 5.0, X + 50.0, Y + 6.0))
    (closed,) = assess([loop], [near_join])
    (opened,) = assess([loop[:-1]], [near_join])  # sin cerrar: la racha se parte
    assert closed.mark == "si"
    assert opened.mark == "no"


# --- CA10 ---------------------------------------------------------------------------------


def test_ca10_dos_trozos_encadenados_comparten_la_racha() -> None:
    """CA10. Dados dos trozos del mismo indicio en los que el último punto de uno es
    exactamente el primero del otro (la zona `SOLAPE` de una franja partida en el arranque del
    anillo), entonces la racha pasa de uno a otro, y cada trozo lleva la mayor racha que lo
    atraviesa (puede superar su propia longitud)."""
    # El trozo 0 sigue al 1 (el último punto del 1 es el primero del 0).
    pieces = [horizontal(X + 60.0, X + 100.0), horizontal(X, X + 60.0)]
    footprint = building(rect(X + 10.0, Y - 5.0, X + 90.0, Y + 5.0))
    first, second = assess(pieces, [footprint])
    assert (first.mark, second.mark) == ("si", "si")
    assert first.longest_run_m == pytest.approx(100.0)
    assert second.longest_run_m == pytest.approx(100.0)
    assert first.longest_run_m is not None
    assert first.longest_run_m > first.length_m  # 40 m de trozo, 100 m de racha
    # Si no se tocan exactamente, cada uno va por su cuenta.
    apart = [horizontal(X + 60.001, X + 100.0), horizontal(X, X + 60.0)]
    assert [a.mark for a in assess(apart, [footprint])] == ["no", "no"]


# --- CA11 ---------------------------------------------------------------------------------


def test_ca11_construccion_de_varias_partes_y_borde_de_tesela() -> None:
    """CA11. Dada una construcción de varias partes (`Geometry` de dos anillos) en la que solo
    la segunda queda a menos de 25 m del trozo, entonces cuenta (lección 0001). Una
    construcción que cruza el borde de dos teselas aparece en las dos y cuenta una sola vez."""
    piece = horizontal(X, X + 300.0)
    two_parts = building(
        rect(X + 100.0, Y + 500.0, X + 120.0, Y + 520.0),  # lejos
        rect(X + 50.0, Y + 3.0, X + 200.0, Y + 8.0),  # cerca
    )
    assert len(two_parts.geometry.rings) == 2
    (result,) = assess([piece], [two_parts])
    assert result.mark == "si"
    # La misma huella desde dos teselas: una sola en el índice y la misma marca.
    border = building(rect(X + 50.0, Y + 3.0, X + 200.0, Y + 8.0))
    twice = ConstructionFootprint("edificio", border.geometry)
    assert len(index_footprints([border, twice])) == 1
    assert assess([piece], [border, twice]) == assess([piece], [border])

    # Por el caso de uso: la tesela A y la B devuelven el mismo edificio (E2 cruza x = 451141).
    class _Twice:
        def get_constructions_in_bbox(self, bbox: BBox) -> ConstructionsInArea:
            return ConstructionsInArea((border, twice), ())

    sink = _Sink()
    report = AssessBuiltZonesUseCase(
        ReportSource(_report(_record(I1, MultiLineGeometry((piece,), 25830)))),
        _Twice(),
        Boundaries((X - 1000.0, Y - 1000.0, X + 1000.0, Y + 1000.0)),
        sink,
        CATASTRO_WFS_TILE_SIDE_M,
    ).execute(INE)
    assert report is not None
    assert [s.assessment.mark for s in report.stretches] == ["si"]


# --- CA12 ---------------------------------------------------------------------------------


def test_ca12_solo_las_teselas_de_la_rejilla_que_tocan_los_trozos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA12. Dado un municipio, entonces solo se piden las teselas de la rejilla
    `municipality_tiles` (la de #37, #128 y #218: mismo bbox exacto, misma caché
    `data/raw/catastro`) que tocan algún trozo ampliado 25 m, cada una una sola vez y por tipo;
    un test fija que la URL cacheada de una tesela es la de la rejilla de #37 (lección de #160)
    y otro que con `--sin-red` y caché completa no hay ninguna llamada de red."""
    write_reports(tmp_path)
    http = CatastroHttp()
    report = warm(tmp_path, http)
    assert sorted(http.calls) == sorted(
        [(tile, t) for tile in (TILE_A, TILE_B) for t in CONSTRUCTION_TYPES]
    )
    assert report.tiles_requested == 2
    # Las teselas son las de la rejilla de #37 sobre el límite del IGN.
    adapter = IgnAdministrativeUnitsAdapter(main.AMBITO_HITO_BBOX_ETRS89, http_get=ign_http)
    [boundary] = adapter.get_municipal_boundaries([INE])
    grid = municipality_tiles(shape_bbox(boundary.geometry), CATASTRO_WFS_TILE_SIDE_M)
    assert {TILE_A, TILE_B} <= set(grid)
    # La URL cacheada (sidecar de la caché cruda) es la de la tesela exacta de la rejilla.
    cached = {
        canonical_url(sidecar["url"], sidecar["params"])
        for sidecar in (
            json.loads(path.read_text("utf-8"))
            for path in (tmp_path / "raw" / "catastro").rglob("*.json")
        )
    }
    expected = {
        canonical_url(WFS_BUILDING_URL, wfs_getfeature_params(type_name, tile))
        for tile in (TILE_A, TILE_B)
        for type_name in CONSTRUCTION_TYPES
    }
    assert cached == expected
    urls = {p.url for p in report.construction_provenance}
    assert urls == expected
    # Con --sin-red y la caché completa, ni Catastro ni el IGN (no_network lanza).
    code, _out, err = run_cli(monkeypatch, capsys, cli_args(tmp_path))
    assert code == 0, err


# --- CA13 ---------------------------------------------------------------------------------


def test_ca13_comportamiento_de_la_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA13. Dada la CLI `zona-edificada`: sin `--municipio` ni `--ambito` sale con 1; un
    municipio sin informe interno sale «sin informe de discrepancias», no escribe y no es
    fallo; un informe publicable (redactado) en `--entrada`, un fichero roto o cualquier otro
    error dan `FALLO <ine>: …`, el lote sigue y sale con 1; un municipio sin indicios
    publicables escribe el fichero con cero trozos; un límite del IGN que falta deja todos los
    trozos `sin_datos` con su motivo y se escribe. `sin_datos` no hace salir con 1 (se avisa).
    Dos ejecuciones sobre la misma caché dan los mismos bytes. La salida (stdout, stderr y
    fichero) no lleva referencias catastrales ni identificadores de construcción."""
    # Sin municipio ni ámbito.
    code, _out, err = run_cli(monkeypatch, capsys, ["zona-edificada"])
    assert code == 1
    assert "--municipio" in err

    # Sin informe interno: no escribe y no es fallo.
    empty = tmp_path / "vacio"
    code, out, err = run_cli(monkeypatch, capsys, cli_args(empty))
    assert code == 0, err
    assert f"{INE}: sin informe de discrepancias; no se escribe fichero" in out
    assert not (empty / "salida").exists()

    # Escenario completo con red (dobles), y luego --sin-red.
    base = tmp_path / "base"
    write_reports(base)
    warm(base, CatastroHttp())
    code, out, err = run_cli(monkeypatch, capsys, cli_args(base))
    assert code == 0, err
    path = base / "salida" / f"{INE}.json"
    assert out.strip() == f"{INE}: 2 trozos (si=1 no=1 sin_datos=0) -> {path}"
    first = path.read_bytes()
    code, out2, err2 = run_cli(monkeypatch, capsys, cli_args(base))
    assert path.read_bytes() == first
    for text in (out, err, out2, err2, first.decode("utf-8")):
        for forbidden in CENTINELAS:
            assert forbidden not in text

    # Un informe publicable en --entrada y un fichero roto: FALLO, el lote sigue, sale con 1.
    for label, entrada in (
        ("publicable", base / "publicable"),
        ("roto", tmp_path / "roto"),
    ):
        if label == "roto":
            entrada.mkdir()
            (entrada / f"{INE}.geojson").write_text("{no es json", "utf-8")
        argv = cli_args(base, entrada=entrada) + ["--municipio", "28013"]
        code, out, err = run_cli(monkeypatch, capsys, argv)
        assert code == 1, label
        assert f"FALLO {INE}: " in err, label
        assert "28013: sin informe de discrepancias" in out, label  # el lote siguió

    # Sin indicios publicables: fichero con cero trozos.
    only_private = tmp_path / "solo_catastro"
    write_reports(
        only_private,
        _report(_record(I3, _line((450300.0, 4436000.0), (450900.0, 4436000.0)), "catastro_vt")),
    )
    code, out, err = run_cli(monkeypatch, capsys, cli_args(only_private))
    assert code == 0, err
    data = output(only_private)
    assert data["trozos"] == []
    assert data["informe_discrepancias"]["indicios"] == 0
    assert data["resumen"] == {"si": 0, "no": 0, "sin_datos": 0}

    # Límite del IGN que falta en la caché: todos sin_datos con su motivo, se escribe, sale 0.
    no_boundary = tmp_path / "sin_limite"
    write_reports(no_boundary)
    code, out, err = run_cli(monkeypatch, capsys, cli_args(no_boundary))
    assert code == 0, err
    data = output(no_boundary)
    assert set(marks(data).values()) == {"sin_datos"}
    assert all("límite municipal del IGN no disponible" in t["motivo"] for t in data["trozos"])
    assert f"aviso {INE}: 2 trozos sin_datos: límite municipal del IGN" in err
    assert f"{INE}: 2 trozos (si=0 no=0 sin_datos=2)" in out


# --- Regresión 2026-12-09: un HTTP 500 de una tesela no aborta el municipio --------------


class _Http500OnTileB(CatastroHttp):
    """Como `CatastroHttp`, pero la tesela B de edificios responde un 500 del servidor."""

    def __call__(self, url: str, params: dict[str, str]) -> bytes:
        if (_bbox(params), params["typenames"]) == (TILE_B, "bu:Building"):
            self.calls.append((TILE_B, "bu:Building"))
            response = requests.Response()
            response.status_code = 500
            response.url = url
            response.raise_for_status()
        return super().__call__(url, params)


def test_http_500_de_una_tesela_deja_sus_trozos_sin_datos_y_no_aborta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Un `HTTPError` (5xx) de una tesela de `wfsBU` deja `sin_datos` los trozos que la tocan
    (I1), el resto (I2) se evalúa igual, se avisa en stderr, sale con 0 y la respuesta de
    error no se cachea: repetir con el servidor sano la pide de nuevo."""
    write_reports(tmp_path)
    argv = [a for a in cli_args(tmp_path) if a != "--sin-red"]
    http = _Http500OnTileB()
    code, out, err = run_cli(monkeypatch, capsys, argv, catastro=http, ign=ign_http)
    assert code == 0, err
    assert "FALLO" not in err
    data = output(tmp_path)
    assert marks(data) == {(I1, 0): "sin_datos", (I2, 0): "no"}
    (trozo,) = [t for t in data["trozos"] if t["indicio"] == I1]
    assert "HTTPError" in trozo["motivo"]
    assert f"aviso {INE}: 1 trozos sin_datos: tesela de Catastro sin datos" in err
    assert data["teselas"] == {"pedidas": 2, "sin_datos": 1}

    # Nada cacheado para esa tesela: con el servidor sano se vuelve a pedir y ya da datos.
    healthy = CatastroHttp()
    code, _out, err = run_cli(monkeypatch, capsys, argv, catastro=healthy, ign=ign_http)
    assert code == 0, err
    assert (TILE_B, "bu:Building") in healthy.calls
    assert "sin_datos" not in set(marks(output(tmp_path)).values())

"""Historia #415: clasificación del planeamiento por trozo de indicio en un informe interno.
ADR 0096.

Todo es sintético salvo CA8 (fixtures reales de IDEM de #398) y CA11 (datos reales del
portátil del fundador, `pendiente-local`). El escenario (`tests/fixtures/planeamiento_trozos`)
escribe la capa con el escritor real de #398 y el informe interno con el de #94 (productor →
consumidor, lección de #160).
"""

import ast
import hashlib
import json
import random
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.discrepancy_files import GeoJsonDiscrepancyReportReader
from parcel_intel.adapters.idem.planning_parsing import parse_wfs_planning_polygons
from parcel_intel.adapters.shapely_geometry.line_zone_cover import ShapelyLineZoneCover
from parcel_intel.cli import main
from parcel_intel.domain.built_zone import line_length
from parcel_intel.domain.geometry import PolygonPart
from parcel_intel.domain.indicio_pieces import indicio_pieces
from parcel_intel.domain.planning_polygon import (
    PlanningCategory,
    UnknownPlanningClassificationError,
    classify_planning,
)
from parcel_intel.domain.planning_stretch import (
    CATEGORY_ORDER,
    PLANNING_STRETCH_METHOD,
    PLANNING_SUM_TOLERANCE_M,
    PlanningContextCategory,
    PlanningZone,
    planning_context_category,
    stretch_planning,
    zone_cover_order,
)
from parcel_intel.domain.published_discrepancy import (
    is_publishable_indicio,
    public_indicio_id,
)
from tests.fixtures.planeamiento_trozos import escenario as esc

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
IDEM_FIXTURES = ROOT / "tests" / "fixtures" / "idem_planeamiento"
C = PlanningContextCategory


# --- Utilidades ---------------------------------------------------------------------------


def run_cli(capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, str, str]:
    args = main._build_parser().parse_args(argv)
    code = args.func(args)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def cli_args(base: Path, *extra: str, entrada: Path | None = None) -> list[str]:
    return [
        "planeamiento-trozos",
        "--municipio",
        esc.INE,
        "--entrada",
        str(entrada if entrada is not None else base / "interno"),
        "--capa",
        str(base / "capa"),
        "--salida",
        str(base / "salida"),
        *extra,
    ]


def scenario(base: Path) -> None:
    esc.write_reports(base)
    esc.write_layer(base / "capa")


def output(base: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((base / "salida" / f"{esc.INE}.json").read_text("utf-8"))
    return data


def stretch(data: dict[str, Any], record_id: str, k: int) -> dict[str, Any]:
    found: list[dict[str, Any]] = [
        t for t in data["trozos"] if (t["indicio"], t["trozo"]) == (record_id, k)
    ]
    assert len(found) == 1
    return found[0]


def _strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def edit_layer(base: Path, change: Any) -> None:
    path = base / "capa" / f"{esc.INE}.geojson"
    data = json.loads(path.read_text("utf-8"))
    change(data)
    path.write_text(json.dumps(data), "utf-8")


def rect_zone(record_id: str, category: C, box: tuple[float, float, float, float]) -> PlanningZone:
    return PlanningZone(record_id, category, (PolygonPart(esc.rect(*box).rings[0]),))


# --- CA1 ----------------------------------------------------------------------------------


def test_ca1_metros_por_categoria_que_suman_la_longitud_y_predominante(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado un trozo y la capa de planeamiento del municipio, cuando se calcula el
    contexto, entonces el trozo lleva los metros dentro de cada categoría
    (`parcelacion_catalogada`, `suelo_urbano`, `suelo_urbanizable_sectorizado`,
    `no_urbanizable`, `sin_clasificar`, y además `suelo_urbanizable_no_sectorizado` y
    `suelo_urbanizable_sin_precisar`; ver Diseño §1), que suman la longitud del trozo
    (tolerancia fija de redondeo, 0,05 m), y la categoría predominante."""
    scenario(tmp_path)
    code, _out, err = run_cli(capsys, cli_args(tmp_path))
    assert code == 0, err
    data = output(tmp_path)
    keys = [c.value for c in CATEGORY_ORDER]
    assert data["categorias"] == keys
    assert PLANNING_SUM_TOLERANCE_M == 0.05
    assert data["reglas"]["tolerancia_suma_m"] == 0.05
    for item in data["trozos"]:
        assert set(item["metros"]) == set(keys)
        assert abs(sum(item["metros"].values()) - item["longitud_m"]) <= 0.05
    first = stretch(data, esc.I1, 0)
    assert first["longitud_m"] == 1100.0
    assert first["metros"] == {
        "parcelacion_catalogada": 200.0,
        "suelo_urbano": 200.0,
        "suelo_urbanizable_sectorizado": 0.0,
        "suelo_urbanizable_sin_precisar": 0.0,
        "suelo_urbanizable_no_sectorizado": 0.0,
        "no_urbanizable": 600.0,
        "sin_clasificar": 100.0,
    }
    assert first["predominante"] == "no_urbanizable"
    assert first["planeamiento"] == "calculado"
    second = stretch(data, esc.I1, 1)
    assert second["metros"]["suelo_urbanizable_sectorizado"] == 500.0
    assert second["metros"]["suelo_urbanizable_no_sectorizado"] == 500.0
    assert second["metros"]["suelo_urbanizable_sin_precisar"] == 1000.0
    assert second["metros"]["no_urbanizable"] == 1000.0
    # Empate exacto 1000/1000: gana la primera en el orden de categorías.
    assert second["predominante"] == "suelo_urbanizable_sin_precisar"
    # Por indicio: la suma de sus trozos.
    [indicio] = [i for i in data["indicios"] if i["indicio"] == esc.I1]
    assert indicio["trozos"] == 2
    assert indicio["longitud_m"] == 4200.0
    assert indicio["metros"]["no_urbanizable"] == 1600.0
    assert indicio["metros"]["sin_clasificar"] == 200.0
    assert data["resumen"]["predominante"]["no_urbanizable"] == 2
    # Un exceso de coma flotante se recorta: la suma sigue siendo la longitud.
    trimmed = stretch_planning(esc.I1, 0, 100.0, {C.SUELO_URBANO: 100.004})
    assert trimmed.metres_of(C.SUELO_URBANO) == pytest.approx(100.0)
    assert trimmed.metres_of(C.SIN_CLASIFICAR) == 0.0


# --- CA2 ----------------------------------------------------------------------------------


def test_ca2_dos_categorias_y_el_reparto_no_depende_del_orden() -> None:
    """CA2. Dado un trozo que cruza dos categorías, entonces ambas salen con sus metros; el
    reparto no depende del orden de los polígonos."""
    zones = [
        rect_zone("a-no-urbanizable", C.NO_URBANIZABLE, (0, 0, 1000, 1000)),
        rect_zone("b-urbano", C.SUELO_URBANO, (1000, 0, 2000, 1000)),
        rect_zone("c-isla", C.PARCELACION_CATALOGADA, (200, 200, 400, 400)),
        rect_zone("d-solape", C.SUELO_URBANIZABLE_SECTORIZADO, (900, 0, 1100, 1000)),
    ]
    line = ((esc.X0 + 100, esc.Y0 + 300), (esc.X0 + 1900, esc.Y0 + 300))
    cover = ShapelyLineZoneCover()
    results = set()
    rng = random.Random(415)
    for _ in range(12):
        shuffled = list(zones)
        rng.shuffle(shuffled)
        ordered = zone_cover_order(shuffled)
        [row] = cover.lengths_inside([line], [z.parts for z in ordered])
        by_category: dict[C, float] = {}
        for zone, metres in zip(ordered, row, strict=True):
            by_category[zone.category] = by_category.get(zone.category, 0.0) + metres
        results.add(tuple(sorted((c.value, round(m, 6)) for c, m in by_category.items())))
    assert len(results) == 1
    [result] = results
    assert dict(result) == {
        "no_urbanizable": 600.0,  # 100..200, 400..900
        "parcelacion_catalogada": 200.0,
        "suelo_urbanizable_sectorizado": 200.0,  # el solape menor gana
        "suelo_urbano": 800.0,
    }


# --- CA3 ----------------------------------------------------------------------------------


def test_ca3_sin_capa_de_planeamiento_sin_datos_con_motivo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Dado un municipio sin capa de planeamiento, entonces los trozos llevan
    `planeamiento: sin_datos` con su motivo y el comando no falla."""
    esc.write_reports(tmp_path)  # sin capa
    code, out, err = run_cli(capsys, cli_args(tmp_path))
    assert code == 0, err
    data = output(tmp_path)
    assert data["trozos"]
    for item in data["trozos"]:
        assert item["planeamiento"] == "sin_datos"
        assert item["metros"] is None
        assert item["predominante"] is None
        assert "capa de planeamiento ausente" in item["motivo"]
    assert all(i["metros"] is None for i in data["indicios"])
    assert data["capa_planeamiento"]["estado"] == "sin_datos"
    assert data["capa_planeamiento"]["sha256"] is None
    assert data["resumen"]["sin_datos"] == len(data["trozos"])
    assert f"AVISO {esc.INE}: capa de planeamiento ausente" in err
    assert f"({len(data['trozos'])} sin_datos)" in out


# --- CA4 ----------------------------------------------------------------------------------


def test_ca4_solo_categorias_metros_y_procedencia(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dado el informe interno, entonces solo lleva categorías, metros y la procedencia de
    la capa; ninguna geometría de la zona ni el texto del instrumento."""
    scenario(tmp_path)
    code, out, err = run_cli(capsys, cli_args(tmp_path))
    assert code == 0, err
    text = (tmp_path / "salida" / f"{esc.INE}.json").read_text("utf-8")
    data = json.loads(text)
    assert "coordinates" not in text
    assert "geometry" not in text
    # #706 (ADR 0130, enmienda del ADR 0096 §6): la lista cerrada de clases de infraestructuras
    # es una constante del método en `reglas.infraestructura`, no un dato por trozo.
    rules = data["reglas"].pop("infraestructura")
    assert rules["clases"] == ["Suelo No Urbanizable Protegido. Infraestructuras"]
    strings = set(_strings(data)) | {out, err}
    for forbidden in (esc.INSTRUMENT, *esc.CLASSIFICATION_TEXTS):
        assert not any(forbidden in s for s in strings), forbidden
    # Ningún id de polígono de IDEM.
    for record_id, *_ in esc.POLYGONS:
        assert record_id not in text
    assert set(data) == {
        "municipio",
        "metodo",
        "uso",
        "aviso",
        "categorias",
        "reglas",
        "informe_discrepancias",
        "capa_planeamiento",
        "resumen",
        "indicios",
        "trozos",
    }
    assert data["uso"] == "solo_uso_interno"
    layer = data["capa_planeamiento"]
    assert layer["estado"] == "disponible"
    assert layer["poligonos"] == len(esc.POLYGONS)
    assert layer["sha256"] == _sha256(tmp_path / "capa" / f"{esc.INE}.geojson")
    assert layer["procedencia"] == {
        "fuente": esc.IDEM.source,
        "url": esc.IDEM.url,
        "fecha_descarga": "2026-12-02",
        "licencia": esc.IDEM.license,
        "redistribucion": "publicable",
    }
    for item in data["trozos"]:
        assert set(item) == {
            "indicio",
            "trozo",
            "longitud_m",
            "planeamiento",
            "metros",
            "predominante",
            "motivo",
            "infraestructura",  # #706
        }


# --- CA5 ----------------------------------------------------------------------------------


def test_ca5_el_informe_publicable_no_cambia(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Dado el informe publicable, entonces no cambia (la publicación es otra historia);
    un test lo comprueba."""
    scenario(tmp_path)
    before = {
        path: _sha256(path)
        for folder in ("interno", "publicable", "capa")
        for path in (tmp_path / folder).iterdir()
    }
    code, _out, err = run_cli(capsys, cli_args(tmp_path))
    assert code == 0, err
    after = {
        path: _sha256(path)
        for folder in ("interno", "publicable", "capa")
        for path in (tmp_path / folder).iterdir()
    }
    assert after == before
    # Solo se escribe el fichero interno de la historia, fuera de site/.
    assert [p.name for p in (tmp_path / "salida").iterdir()] == [f"{esc.INE}.json"]
    assert not list((ROOT / "site").rglob("*planeamiento_trozo*"))


# --- CA6 ----------------------------------------------------------------------------------


def test_ca6_determinista_sin_llm_y_sin_red(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA6. El cálculo es determinista, sin LLM y sin red."""
    import socket

    def no_network(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("planeamiento-trozos no debe abrir conexiones")

    monkeypatch.setattr(socket, "create_connection", no_network)
    monkeypatch.setattr(socket.socket, "connect", no_network)
    scenario(tmp_path)
    code, _out, err = run_cli(capsys, cli_args(tmp_path))
    assert code == 0, err
    path = tmp_path / "salida" / f"{esc.INE}.json"
    first = path.read_bytes()
    code, _out, err = run_cli(capsys, cli_args(tmp_path))
    assert code == 0, err
    assert path.read_bytes() == first
    assert first.endswith(b"\n")
    assert json.loads(first)["metodo"] == PLANNING_STRETCH_METHOD == "planeamiento_trozo@2"  # #706
    # Ninguna fecha de generación: la única fecha es la de descarga de la capa.
    assert first.decode("utf-8").count("2026-") == 1
    # Ningún módulo de la historia importa un LLM ni un cliente HTTP.
    src = ROOT / "src" / "parcel_intel"
    for path in (
        src / "domain" / "planning_stretch.py",
        src / "application" / "assess_planning_stretches.py",
        src / "adapters" / "road_layer_files" / "planning_reader.py",
        src / "adapters" / "shapely_geometry" / "line_zone_cover.py",
        src / "adapters" / "planning_stretch_files" / "json_writer.py",
    ):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.ImportFrom | ast.Import):
                names = [node.module or ""] if isinstance(node, ast.ImportFrom) else []
                names += [alias.name for alias in node.names]
                for name in names:
                    lowered = name.lower()
                    assert "deepseek" not in lowered and "llm" not in lowered, path
                    assert lowered.split(".")[0] not in {"requests", "urllib", "http"}, path


# --- CA7 ----------------------------------------------------------------------------------


def test_ca7_la_isla_gana_sea_cual_sea_su_categoria(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA7 (añadido por el arquitecto). Dado un polígono `suelo_urbano` que en IDEM ocupa un
    hueco de un polígono `no_urbanizable` (la capa de #398 no conserva los huecos, así que los
    dos cubren esa zona), cuando un trozo la cruza, entonces sus metros cuentan como
    `suelo_urbano` y no como `no_urbanizable` ni dos veces. Lo mismo con los papeles cambiados
    (una isla `no_urbanizable` dentro de un `suelo_urbano`): la isla gana."""
    scenario(tmp_path)
    code, _out, err = run_cli(capsys, cli_args(tmp_path))
    assert code == 0, err
    data = output(tmp_path)
    # Isla urbana (y parcelación) dentro de no urbanizable: 200 m cada una, sin contar dos veces.
    first = stretch(data, esc.I1, 0)
    assert first["metros"]["suelo_urbano"] == 200.0
    assert first["metros"]["parcelacion_catalogada"] == 200.0
    assert first["metros"]["no_urbanizable"] == 600.0
    assert sum(first["metros"].values()) == pytest.approx(first["longitud_m"])
    # Papeles cambiados: isla no urbanizable dentro de urbano.
    second = stretch(data, esc.I2, 0)
    assert second["metros"]["no_urbanizable"] == 200.0
    assert second["metros"]["suelo_urbano"] == 1800.0
    assert second["metros"]["sin_clasificar"] == 0.0
    assert second["predominante"] == "suelo_urbano"


# --- CA8 ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("general", "detail", "expected"),
    [
        ("Urbanizable Programado", "", C.SUELO_URBANIZABLE_SECTORIZADO),
        ("Suelo Apto Para Urbanizar", "Suelo Apto Para Urbanizar", C.SUELO_URBANIZABLE_SECTORIZADO),
        ("Urbanizable No Programado", "", C.SUELO_URBANIZABLE_NO_SECTORIZADO),
        ("Suelo Urbanizable", "Suelo Urbanizable", C.SUELO_URBANIZABLE_SIN_PRECISAR),
        ("Urbanizable Programado", "No Programado", C.SUELO_URBANIZABLE_SIN_PRECISAR),
        ("Suelo Urbanizable Sectorizado", "", C.SUELO_URBANIZABLE_SECTORIZADO),
        ("Suelo Urbanizable No Sectorizado", "", C.SUELO_URBANIZABLE_NO_SECTORIZADO),
        ("Urbanizable Programado (APLAZADO)", "", C.SUELO_URBANIZABLE_SECTORIZADO),
        ("Suelo Urbano No Consolidado", "Suelo Urbano", C.SUELO_URBANO),
        ("Suelo No Urbanizable Común", "Suelo no urbanizable común", C.NO_URBANIZABLE),
        (
            "Suelo No Urbanizable Común",
            "No urbanizable incluido en Catalogo de parcelaciones ilegales",
            C.PARCELACION_CATALOGADA,
        ),
    ],
)
def test_ca8_tabla_de_categorias(general: str, detail: str, expected: C) -> None:
    """CA8 (añadido). Dado el valor de clasificación de cada polígono, entonces la categoría
    sigue la tabla de Diseño §1: «Programado» y «Apto para urbanizar» →
    `suelo_urbanizable_sectorizado`; «No Programado» → `suelo_urbanizable_no_sectorizado`;
    «Suelo Urbanizable» sin más → `suelo_urbanizable_sin_precisar`; un polígono cuyo
    `clasificacion_general` y `clasificacion_detalle` dicen cosas distintas sobre la
    sectorización (Aranjuez tiene uno: general «Programado», detalle «No Programado») →
    `suelo_urbanizable_sin_precisar`. Un valor fuera de la tabla hace fallar ese municipio
    (`FALLO <ine>: …`, sin repetir el valor; el lote sigue y el comando sale con 1) y no se
    escribe nada de él."""
    assert planning_context_category(classify_planning(general, detail), general, detail) is (
        expected
    )


def test_ca8_valores_reales_y_fallo_ante_un_valor_fuera_de_la_tabla(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8 (añadido), segunda parte: las fixtures reales de IDEM no lanzan, y un valor fuera de
    la tabla hace fallar el municipio sin repetirlo y sin escribir nada; el lote sigue."""
    seen: set[C] = set()
    for name in ("28043", "28052", "28157"):
        xml = (IDEM_FIXTURES / f"wfs_clasificacion_municipio_{name}.xml").read_bytes()
        polygons = parse_wfs_planning_polygons(xml)
        assert polygons
        for raw in polygons:
            general = raw["general_classification"]
            detail = raw["detailed_classification"]
            seen.add(planning_context_category(classify_planning(general, detail), general, detail))
    assert C.SUELO_URBANIZABLE_SIN_PRECISAR in seen  # Colmenar, «Suelo Urbanizable»
    assert C.SUELO_URBANIZABLE_SECTORIZADO in seen  # Valdelaguna, «Apto Para Urbanizar»
    assert C.PARCELACION_CATALOGADA in seen

    invented = "Urbanizable Tipo Inventado"
    with pytest.raises(UnknownPlanningClassificationError) as raised:
        planning_context_category(PlanningCategory.URBANIZABLE, invented, "")
    assert invented not in str(raised.value)

    esc.write_reports(tmp_path)
    with_invented = (
        *esc.POLYGONS,
        ("ur-inventado", invented, "", (4000.0, 0.0, 4500.0, 1000.0)),
    )
    esc.write_layer(tmp_path / "capa", esc.planning_layer(with_invented))
    code, out, err = run_cli(capsys, [*cli_args(tmp_path), "--municipio", "28013"])
    # Desde #997 una clasificación fuera de la tabla no aborta el municipio: se cuenta como
    # «no clasificable» y sus metros quedan sin clasificar (nunca en una clase existente).
    assert code == 0
    assert "no clasificables" in err
    assert "Inventado" not in err + out
    assert "28013: sin informe de discrepancias" in out  # el lote siguió
    assert (tmp_path / "salida" / f"{esc.INE}.json").exists()


# --- CA9 ----------------------------------------------------------------------------------


def _breakers() -> dict[str, Any]:
    def unreadable(_data: dict[str, Any]) -> None:
        raise NotImplementedError  # se sustituye por texto no JSON

    def other_municipality(data: dict[str, Any]) -> None:
        data["properties"]["municipio"] = "28013"

    def repeated_id(data: dict[str, Any]) -> None:
        data["features"][1]["id"] = data["features"][0]["id"]

    def hole(data: dict[str, Any]) -> None:
        polygon = data["features"][0]["geometry"]["coordinates"]
        x, y = polygon[0][0]
        polygon.append(
            [[x + 10, y + 10], [x + 20, y + 10], [x + 20, y + 20], [x + 11, y + 10]]
        )  # hueco sin cerrar (#697)

    def extra_key(data: dict[str, Any]) -> None:
        data["features"][0]["properties"]["titular"] = "Fulano"

    def wrong_category(data: dict[str, Any]) -> None:
        data["features"][0]["properties"]["categoria"] = "urbano"

    return {
        "ilegible": unreadable,
        "otro municipio": other_municipality,
        "id repetido": repeated_id,
        "hueco sin cerrar": hole,
        "clave fuera de la lista blanca": extra_key,
        "categoria que no corresponde": wrong_category,
    }


@pytest.mark.parametrize("case", list(_breakers()))
def test_ca9_capa_no_valida_falla_el_municipio(
    case: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA9 (añadido). Dado un fichero de planeamiento ilegible, de otro municipio, con un id
    repetido, con un hueco sin cerrar, con una clave fuera de la lista blanca o cuya
    `categoria` no corresponde a sus textos de clasificación, entonces ese municipio falla
    (`FALLO <ine>: capa de planeamiento: <motivo>`) y no se escribe; una capa que existe pero
    tiene cero polígonos deja todos los trozos `sin_datos` con su motivo y no es fallo."""
    scenario(tmp_path)
    if case == "ilegible":
        (tmp_path / "capa" / f"{esc.INE}.geojson").write_text("{no es json", "utf-8")
    else:
        edit_layer(tmp_path, _breakers()[case])
    code, out, err = run_cli(capsys, cli_args(tmp_path))
    assert code == 1, case
    assert f"FALLO {esc.INE}: capa de planeamiento: " in err, (case, err)
    assert "Fulano" not in err + out
    assert "nu-grande" not in err  # el motivo nombra la posición, no el id
    assert not (tmp_path / "salida").exists()


def test_ca9_capa_vacia_deja_sin_datos_y_no_es_fallo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA9 (añadido), capa vacía: cero polígonos → todos los trozos `sin_datos` con su
    motivo; no es fallo."""
    esc.write_reports(tmp_path)
    esc.write_layer(tmp_path / "capa", esc.planning_layer(()))
    code, _out, err = run_cli(capsys, cli_args(tmp_path))
    assert code == 0, err
    data = output(tmp_path)
    assert data["trozos"]
    assert {t["planeamiento"] for t in data["trozos"]} == {"sin_datos"}
    assert {t["motivo"] for t in data["trozos"]} == {
        "la capa de planeamiento no tiene polígonos en el municipio"
    }
    assert data["capa_planeamiento"]["estado"] == "sin_datos"
    assert data["capa_planeamiento"]["poligonos"] == 0
    assert data["capa_planeamiento"]["sha256"] is not None
    assert f"AVISO {esc.INE}: la capa de planeamiento no tiene polígonos" in err


# --- CA10 ---------------------------------------------------------------------------------


def test_ca10_franja_por_pseudo_ejes_y_coherencia_con_el_interno(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA10 (añadido). Dado un indicio cuya zona es una franja (`Geometry`), entonces sus
    trozos son los pseudo-ejes de `indicio_pieces` y se miden igual; el fichero cumple la
    regla de coherencia del ADR 0084 §8 (mismo `record_id`, número de trozos y `longitud_m` a
    0,01 m que `indicio_pieces` del interno)."""
    scenario(tmp_path)
    code, _out, err = run_cli(capsys, cli_args(tmp_path))
    assert code == 0, err
    data = output(tmp_path)
    report = GeoJsonDiscrepancyReportReader(tmp_path / "interno").get_report(esc.INE)
    expected: list[tuple[str, int, float]] = []
    for record in report.records:
        if not is_publishable_indicio(record.discrepancy):
            continue
        for k, piece in enumerate(indicio_pieces(record.discrepancy.zone)):
            expected.append((record.record_id, k, line_length(piece)))
    got = [(t["indicio"], t["trozo"], t["longitud_m"]) for t in data["trozos"]]
    assert [(r, k) for r, k, _ in got] == [(r, k) for r, k, _ in expected]
    for (_, _, length), (_, _, wanted) in zip(got, expected, strict=True):
        assert abs(length - wanted) <= 0.01
    assert esc.I4 not in {r for r, _, _ in got}  # no publicable
    assert data["informe_discrepancias"]["indicios"] == 3
    # La franja: sus pseudo-ejes, medidos igual (toda dentro de no urbanizable).
    strip = [t for t in data["trozos"] if t["indicio"] == esc.I3]
    assert strip
    for item in strip:
        assert item["metros"]["no_urbanizable"] == pytest.approx(item["longitud_m"], abs=0.01)
        assert item["predominante"] == "no_urbanizable"


# --- CA11 ---------------------------------------------------------------------------------

REAL_DERIVED = ROOT / "data" / "derived"
REAL_INTERNAL = REAL_DERIVED / "discrepancias" / "interno"
REAL_LAYERS = REAL_DERIVED / "planeamiento"
EXPECTED_CATALOGUED = {"70c67d8a76453f80": 872.0, "b51a5678a4bb1b67": 2210.0}
ARANJUEZ = "28013"
ARANJUEZ_ID = "231fadde71671e41"
URBAN_AND_URBANIZABLE = (
    C.SUELO_URBANO,
    C.SUELO_URBANIZABLE_SECTORIZADO,
    C.SUELO_URBANIZABLE_SIN_PRECISAR,
    C.SUELO_URBANIZABLE_NO_SECTORIZADO,
)


def _metres_by_public_id(code: str, tmp_path: Path) -> dict[str, dict[C, float]]:
    use_case = main.build_planning_stretch_use_case(REAL_INTERNAL, REAL_LAYERS, tmp_path)
    result = use_case.execute(code)
    assert result is not None
    assert result.layer_status == "disponible", result.layer_reason
    report = GeoJsonDiscrepancyReportReader(REAL_INTERNAL).get_report(code)
    public = {r.record_id: public_indicio_id(r.discrepancy) for r in report.records}
    totals: dict[str, dict[C, float]] = {}
    for item in result.stretches:
        bucket = totals.setdefault(public[item.record_id], dict.fromkeys(CATEGORY_ORDER, 0.0))
        for category in CATEGORY_ORDER:
            bucket[category] += item.metres_of(category)
    return totals


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca11_datos_reales_de_colmenar_y_aranjuez(tmp_path: Path) -> None:
    """CA11 (añadido, `pendiente-local`). Con los datos reales del portátil del fundador
    (capas de `planeamiento-municipios --sin-red` y discrepancias de `main`):
    `70c67d8a76453f80` suma unos 872 m y `b51a5678a4bb1b67` unos 2.210 m de
    `parcelacion_catalogada` (± 5 %); `231fadde71671e41` (Aranjuez) suma unos 3,9 km entre
    `suelo_urbano` y las tres categorías urbanizables. El resultado (por indicio, sin ids de
    Catastro) se pega en la PR.

    (Ids públicos: se casan con `public_indicio_id` sobre el informe interno, como #414 CA7. Se
    salta con motivo si faltan los ficheros. En local:
    `uv run pytest -m "acceptance and integration" tests/acceptance/test_historia_415.py`.)"""
    for code in (esc.INE, ARANJUEZ):
        if not (REAL_INTERNAL / f"{code}.geojson").is_file():
            pytest.skip(f"falta data/derived/discrepancias/interno/{code}.geojson")
        if not (REAL_LAYERS / f"{code}.geojson").is_file():
            pytest.skip(f"falta data/derived/planeamiento/{code}.geojson")
    colmenar = _metres_by_public_id(esc.INE, tmp_path / "colmenar")
    for public_id, wanted in EXPECTED_CATALOGUED.items():
        assert public_id in colmenar, public_id
        got = colmenar[public_id][C.PARCELACION_CATALOGADA]
        print(f"{public_id}: parcelacion_catalogada={got:.1f} m")
        assert abs(got - wanted) <= 0.05 * wanted, (public_id, got)
    aranjuez = _metres_by_public_id(ARANJUEZ, tmp_path / "aranjuez")
    assert ARANJUEZ_ID in aranjuez
    urban = sum(aranjuez[ARANJUEZ_ID][c] for c in URBAN_AND_URBANIZABLE)
    print(f"{ARANJUEZ_ID}: urbano+urbanizable={urban:.1f} m")
    assert abs(urban - 3900.0) <= 0.05 * 3900.0, urban

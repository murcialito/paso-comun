"""Historia #625 — cita «consta en el callejero oficial» en los indicios (ADR 0117).

Datos SINTÉTICOS: las capas de `tests/fixtures/discrepancias_publicar/entrada/` (#94) y una
capa del callejero escrita con el escritor real de #624 cuyo único vial sigue el pseudo-eje
del indicio `DESPLAZAMIENTO` (R-3). Ningún nombre ni código de vial es real.
"""

import contextlib
import copy
import dataclasses
import io
import json
import math
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.discrepancy_files import GeoJsonDiscrepancyReportReader
from parcel_intel.adapters.published_layers import (
    GeoJsonPublishedDiscrepancySink,
    PublishedLayerError,
)
from parcel_intel.adapters.road_layer_files.street_directory_writer import (
    GeoJsonStreetRoadLayerWriter,
)
from parcel_intel.adapters.shapely_geometry.line_proximity_cover import ShapelyLineProximityCover
from parcel_intel.application.build_street_citations import BuildStreetCitationsUseCase
from parcel_intel.cli import main
from parcel_intel.domain import street_directory_citation as citation_module
from parcel_intel.domain.convergence import image_axis
from parcel_intel.domain.geometry import Line, MultiLineGeometry, multiline_length
from parcel_intel.domain.indicio_package import (
    PublishedIndicioFeature,
    indicio_fingerprint,
    indicio_package_problems,
    parse_reviewable_indicio,
)
from parcel_intel.domain.public_card import TextValidation, banned_words_in
from parcel_intel.domain.published_discrepancy import (
    indicio_stretches,
    published_indicio_ids,
)
from parcel_intel.domain.road_name import RoadCriterion
from parcel_intel.domain.street_directory import (
    STREET_DIRECTORY_ATTRIBUTION,
    MunicipalStreetRoadLayer,
    StreetDirectoryRoad,
    StreetRoad,
)
from parcel_intel.domain.street_directory_citation import (
    STREET_CITATION_NOTICE,
    STREET_CITATION_TEXT,
    STREET_CITATION_TEXT_VALIDATION,
    CitableStreetRoad,
    StreetCitationMatch,
    compute_street_citation_text_hash,
    publish_street_citation,
    street_citation_text_fingerprint,
    without_approved_street_citation,
)
from tests.acceptance import test_historia_315 as h315
from tests.convergence_support import FakeStreetRoadLayers, empty_street_layer
from tests.fixtures.backoffice_indicios.generar import mutated
from tests.indicio_publication_support import empty_street_road_layer, indicio_publication_options
from tests.network_guard import no_network

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "discrepancias_publicar" / "entrada"
INE = "28043"
LAYER_COMMAND = "callejero-caminos-municipios"
ROW_LABEL = "Callejero oficial del municipio"
X0, Y0 = 465000.0, 4440000.0


# --- Utilidades ---------------------------------------------------------------------------


def _run(argv: list[str]) -> int:
    parsed = main._build_parser().parse_args(argv)
    code: int = parsed.func(parsed)
    return code


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _snapshot(directory: Path) -> dict[str, bytes]:
    if not directory.exists():
        return {}
    return {
        str(path.relative_to(directory)): path.read_bytes()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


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


def _road(cdvial: str, name: str, line: Line) -> StreetRoad:
    geometry = MultiLineGeometry((line,), 25830)
    source = StreetDirectoryRoad(cdvial, "Cmno", name, INE, geometry)
    return StreetRoad(
        source=source,
        criterion=RoadCriterion.TYPE_AND_NAME,
        geometry=geometry,
        length_m=multiline_length(geometry),
    )


def _write_street_layer(capas: Path, *roads: StreetRoad) -> None:
    empty = empty_street_road_layer(INE)
    layer = MunicipalStreetRoadLayer(
        municipality=empty.municipality,
        roads=roads,
        provenance=empty.provenance,
        source_sha256=empty.source_sha256,
        data_date=empty.data_date,
        municipality_road_count=len(roads),
        discarded_outside=0,
        degenerate_parts=0,
    )
    GeoJsonStreetRoadLayerWriter(capas / "callejero_caminos").write(layer)


def _publish(
    scenario: dict[str, Any], capas: Path, site: Path, *extra: str
) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = _run(
            [
                "publicar-discrepancias",
                "--municipio",
                INE,
                "--entrada",
                str(scenario["publicable"]),
                "--salida",
                str(site),
                *scenario["options"],
                "--capas",
                str(capas),
                *extra,
            ]
        )
    return code, out.getvalue(), err.getvalue()


@pytest.fixture(scope="module")
def scenario(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """Publica dos veces las capas de #94: con un vial del callejero sobre el pseudo-eje del
    indicio DESPLAZAMIENTO (R-3) y con la capa vacía versionada."""
    base = tmp_path_factory.mktemp("h625")
    capas = base / "capas"
    shutil.copytree(FIXTURES, capas)
    derived = base / "discrepancias"
    with contextlib.redirect_stdout(io.StringIO()):
        assert (
            _run(
                [
                    "discrepancias",
                    "--municipio",
                    INE,
                    "--entrada",
                    str(capas),
                    "--salida",
                    str(derived),
                ]
            )
            == 0
        )
    publicable = GeoJsonDiscrepancyReportReader(derived / "publicable").get_report(INE)
    internal = GeoJsonDiscrepancyReportReader(derived / "interno").get_report(INE)
    ids = published_indicio_ids(publicable)
    by_record = {record.record_id: record for record in internal.records}
    target_id = target_axis = None
    for (record_id, public_id), stretch in zip(
        ids, indicio_stretches(publicable, internal), strict=True
    ):
        if by_record[record_id].discrepancy.kind == "DESPLAZAMIENTO":
            target_id, target_axis = public_id, image_axis(stretch.shape)
    assert target_id is not None and target_axis is not None
    # El caso es alcanzable (lección de #542): el pseudo-eje mide más de 50 m.
    assert multiline_length(target_axis) >= 50.0
    (axis_line,) = target_axis.lines
    _write_street_layer(capas, _road("04300001", "Camino Sintético del Indicio", axis_line))
    options = indicio_publication_options(derived / "publicable", FIXTURES, work=base / "w")
    scenario: dict[str, Any] = {
        "base": base,
        "capas": capas,
        "publicable": derived / "publicable",
        "options": options,
        "target": target_id,
    }
    site = base / "site"
    code, out, err = _publish(scenario, capas, site)
    assert code == 0, err
    control = base / "site_vacio"
    code, _, err = _publish(scenario, FIXTURES, control)
    assert code == 0, err
    scenario.update(
        site=site,
        control=control,
        out=out,
        document=_load(site / "discrepancias" / f"{INE}.geojson"),
        sidecar=_load(site / "discrepancias" / f"{INE}.geojson.procedencia.json"),
        control_document=_load(control / "discrepancias" / f"{INE}.geojson"),
        control_sidecar=_load(control / "discrepancias" / f"{INE}.geojson.procedencia.json"),
    )
    return scenario


def _rows(feature: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = feature["properties"]["convergencia"]["filas"]
    return rows


def _cited(feature: dict[str, Any]) -> bool:
    return any(row["fuente"] == "callejero_oficial" for row in _rows(feature))


def _use_case(*roads: CitableStreetRoad) -> BuildStreetCitationsUseCase:
    layer = dataclasses.replace(empty_street_layer(INE), roads=tuple(roads))
    return BuildStreetCitationsUseCase(
        FakeStreetRoadLayers({INE: layer}), ShapelyLineProximityCover()
    )


def _citable(cdvial: str, name: str, *lines: Line) -> CitableStreetRoad:
    return CitableStreetRoad(
        cdvial, name, RoadCriterion.NAME, MultiLineGeometry(tuple(lines), 25830)
    )


def _match(stretch: Line, *roads: CitableStreetRoad) -> StreetCitationMatch | None:
    feature = MultiLineGeometry((stretch,), 25830)
    result = _use_case(*roads).execute(INE, {"r": (feature,)})
    (match,) = result.matches["r"]
    return match


def _h(x0: float, x1: float, y: float = 0.0) -> Line:
    return ((X0 + x0, Y0 + y), (X0 + x1, Y0 + y))


# --- CA1 ----------------------------------------------------------------------------------


def test_ca1_fraccion_a_10_m_del_eje_y_umbrales() -> None:
    """CA1. Dado un indicio y la capa de #624 del municipio cuando se calcula entonces, por
    tramo del indicio, se mide la fracción de su longitud a ≤ 10 m del eje de algún vial de la
    capa (EPSG:25830, shapely tras un port de cobertura de líneas como `LineZoneCoverPort`);
    hay coincidencia si la fracción ≥ 0,5 y los metros ≥ 50 (valores iniciales NO
    validados)."""
    # Tramo de 200 m; vial paralelo a 8 m de 0 a 120 m: cubre 120 + 6 (remate redondo) m.
    match = _match(_h(0, 200), _citable("04300001", "Camino A", _h(0, 120, 8)))
    assert match is not None
    assert match.stretch_length_m == 200.0
    # El buffer es un polígono (8 segmentos por cuarto de círculo): el remate mide algo menos.
    assert match.union_covered_m == pytest.approx(126.0, abs=0.2)
    assert match.fraction == pytest.approx(0.63, abs=0.001)
    thresholds = citation_module.STREET_CITATION_THRESHOLDS
    assert (thresholds.distance_m, thresholds.min_fraction, thresholds.min_length_m) == (
        10.0,
        0.5,
        50.0,
    )
    assert citation_module.STREET_CITATION_THRESHOLDS_VALIDATED is False


# --- CA2 ----------------------------------------------------------------------------------


def test_ca2_solo_nombre_y_criterio_gana_el_de_mas_longitud() -> None:
    """CA2. Dado un tramo con coincidencia cuando se escribe el resultado entonces lleva solo
    el nombre del vial y su `criterio` (tipo/nombre), nunca `cdvial` ni geometría de la capa;
    con varios viales gana el de mayor longitud cubierta (empate: nombre)."""
    fields = {f.name for f in dataclasses.fields(StreetCitationMatch)}
    assert fields == {
        "road_name",
        "criterion",
        "covered_m",
        "union_covered_m",
        "stretch_length_m",
        "fraction",
    }
    corto = _citable("04300001", "Camino Corto", _h(0, 60, 5))
    largo = _citable("04300002", "Camino Largo", _h(80, 200, 5))
    match = _match(_h(0, 200), corto, largo)
    assert match is not None
    assert (match.road_name, match.criterion) == ("Camino Largo", RoadCriterion.NAME)
    assert "04300002" not in repr(match)


# --- CA3 ----------------------------------------------------------------------------------


def test_ca3_capa_ausente_ilegible_o_de_otro_municipio(
    scenario: dict[str, Any], tmp_path: Path
) -> None:
    """CA3. Dada una capa ausente, ilegible o de otro municipio cuando se calcula entonces el
    municipio falla con motivo y pista de regenerar (`callejero-caminos-municipios`), sin
    repetir valores; una capa vacía da «sin coincidencia», nunca error."""
    path_in = Path("callejero_caminos") / f"{INE}.geojson"

    def broken(name: str, content: str | None) -> Path:
        capas = tmp_path / name
        shutil.copytree(FIXTURES, capas)
        target = capas / path_in
        if content is None:
            target.unlink()
        else:
            target.write_text(content, encoding="utf-8")
        return capas

    other = json.loads((FIXTURES / "callejero_caminos" / "28045.geojson").read_text("utf-8"))
    bad_cdvial = _load(scenario["capas"] / path_in)
    bad_cdvial["features"][0]["properties"]["cdvial"] = "VALOR-SECRETO"
    cases = {
        "ausente": (None, f"sin capa del callejero; regenera con {LAYER_COMMAND}"),
        "ilegible": ("{no es json", "capa del callejero no válida ("),
        "otro": (
            json.dumps(other),
            f"capa del callejero de otro municipio; regenera con {LAYER_COMMAND}",
        ),
        "valor": (json.dumps(bad_cdvial), "capa del callejero no válida ("),
    }
    for name, (content, expected) in cases.items():
        site = tmp_path / f"site_{name}"
        code, _, err = _publish(scenario, broken(name, content), site)
        assert code == 1, name
        assert f"ERROR {INE}: callejero oficial: {expected}" in err, (name, err)
        assert f"regenera con {LAYER_COMMAND}" in err, name
        assert "VALOR-SECRETO" not in err and str(tmp_path) not in err.split("\n")[0], name
        assert _snapshot(site) == {}, name
    # Capa vacía (la versionada): sin coincidencia, sin error.
    assert not any(_cited(f) for f in scenario["control_document"]["features"])


# --- CA4 ----------------------------------------------------------------------------------


def test_ca4_fila_informativa_sin_cambiar_confianza_ni_veredicto(scenario: dict[str, Any]) -> None:
    """CA4. Dada la cita cuando se publica entonces es una fila informativa nueva («Callejero
    oficial del municipio») en la tabla de convergencia y en la ficha del indicio; no cambia
    `confianza`, `convergencia` (el veredicto y el recuento de fuentes) ni el orden; lleva el
    texto aprobado por el fundador con su marca de huella (sin marca o con otra huella no se
    publica y sale con 1), la atribución «Comunidad de Madrid. Instituto de Estadística,
    Callejero de la Comunidad de Madrid (CC BY 4.0)» y el aviso de «orientativo»."""
    features = scenario["document"]["features"]
    control = scenario["control_document"]["features"]
    assert [f["id"] for f in features] == [f["id"] for f in control]
    (target,) = [f for f in features if f["id"] == scenario["target"]]
    row = _rows(target)[-1]
    assert row == {
        "fuente": "callejero_oficial",
        "rotulo": ROW_LABEL,
        "tipo_evidencia": "informativa",
        "valor": "consta",
        "texto": STREET_CITATION_TEXT,
        "anio": "2026",
        "fecha_consulta": "2026-12-05",
        "enlaces": [],
        "atribucion": [STREET_DIRECTORY_ATTRIBUTION, STREET_CITATION_NOTICE],
    }
    assert STREET_DIRECTORY_ATTRIBUTION == (
        "Comunidad de Madrid. Instituto de Estadística, Callejero de la Comunidad de Madrid "
        "(CC BY 4.0)"
    )
    assert "meramente orientativo" in STREET_CITATION_NOTICE
    for feature, twin in zip(features, control, strict=True):
        props, twin_props = feature["properties"], twin["properties"]
        assert props["confianza"] == twin_props["confianza"]
        rows = [r for r in _rows(feature) if r["fuente"] != "callejero_oficial"]
        assert rows == _rows(twin)  # mismas filas de trazado e imagen, en el mismo orden
        without = {**props["convergencia"], "filas": rows}
        assert without == twin_props["convergencia"]
        assert {k: v for k, v in props.items() if k != "convergencia"} == {
            k: v for k, v in twin_props.items() if k != "convergencia"
        }
    # El texto canónico y su marca.
    assert STREET_CITATION_TEXT_VALIDATION is not None
    assert STREET_CITATION_TEXT_VALIDATION.text_hash == compute_street_citation_text_hash()
    assert f"TEXTO|{STREET_CITATION_TEXT}" in street_citation_text_fingerprint()


@pytest.mark.parametrize("mark", ["sin_marca", "otra_huella"])
def test_ca4_sin_marca_o_con_otra_huella_sale_con_1(
    scenario: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mark: str
) -> None:
    """CA4 (marca). Sin marca o con otra huella no se publica y sale con 1."""
    value = (
        None
        if mark == "sin_marca"
        else TextValidation(
            STREET_CITATION_TEXT_VALIDATION.validated_by_founder,  # type: ignore[union-attr]
            STREET_CITATION_TEXT_VALIDATION.validation_url,  # type: ignore[union-attr]
            "0" * 64,
        )
    )
    monkeypatch.setattr(citation_module, "STREET_CITATION_TEXT_VALIDATION", value)
    site = tmp_path / "site"
    code, _, err = _publish(scenario, scenario["capas"], site)
    assert code == 1
    assert (
        "callejero oficial: los textos de la cita del callejero no tienen el visto bueno del "
        "fundador"
    ) in err
    assert _snapshot(site) == {}


# --- CA5 ----------------------------------------------------------------------------------


def test_ca5_sin_coincidencia_no_hay_texto_de_ausencia(scenario: dict[str, Any]) -> None:
    """CA5. Dado un indicio sin coincidencia cuando se publica entonces no hay texto de
    ausencia («no consta» no se afirma: el callejero es postal y parcial)."""
    features = scenario["document"]["features"]
    without = [f for f in features if not _cited(f)]
    assert without, "el escenario debe tener indicios sin coincidencia"
    for feature in [*without, *scenario["control_document"]["features"]]:
        text = json.dumps(feature, ensure_ascii=False).casefold()
        assert "callejero" not in text and "no consta" not in text
    assert all(
        row["valor"] == "consta"
        for f in features
        for row in _rows(f)
        if row["tipo_evidencia"] == "informativa"
    )


# --- CA6 ----------------------------------------------------------------------------------


def test_ca6_reproducible_byte_a_byte_sin_red(scenario: dict[str, Any], tmp_path: Path) -> None:
    """CA6. Resultado reproducible byte a byte, sin red ni LLM."""
    first, second = tmp_path / "a", tmp_path / "b"
    with no_network():
        assert _publish(scenario, scenario["capas"], first)[0] == 0
        assert _publish(scenario, scenario["capas"], second)[0] == 0
    assert _snapshot(first) == _snapshot(second) == _snapshot(scenario["site"])
    source = (ROOT / "src/parcel_intel/application/build_street_citations.py").read_text("utf-8")
    assert "llm" not in source.casefold() and "deepseek" not in source.casefold()


# --- CA7 ----------------------------------------------------------------------------------


def _ring(radius: float, vertices: int = 96) -> Line:
    points = [
        (
            X0 + radius * math.cos(2 * math.pi * k / vertices),
            Y0 + radius * math.sin(2 * math.pi * k / vertices),
        )
        for k in range(vertices)
    ]
    return (*points, points[0])


def test_ca7_casos_geometricos_no_triviales() -> None:
    """CA7. Casos geométricos no triviales (lección de #542: el desarrollador dibuja cada caso
    sintético y comprueba que el resultado esperado es alcanzable, contando los remates
    redondos de la zona de 10 m): (a) tramo recto de 200 m con un vial paralelo a 8 m en 120 m
    → coincidencia; el mismo vial a 12 m → sin coincidencia; (b) tramo de 40 m cubierto entero
    → sin coincidencia (< 50 m); (c) tramo de 200 m con 90 m cubiertos → sin coincidencia
    (fracción < 0,5); (d) dos viales que cubren cada uno el 30 % de un tramo de 200 m sin
    solaparse → coincidencia (cuenta la unión) y gana el que cubre más; con la misma longitud
    cubierta, gana el nombre menor; (e) un vial que forma un anillo cerrado de 150 m de radio
    con el tramo dentro, a más de 10 m de él → sin coincidencia (la zona de 10 m conserva el
    hueco del anillo; por eso no se reutiliza `LineBufferingPort`, ver Diseño §1)."""
    stretch = _h(0, 200)
    # (a) Remate redondo a 8 m: 2·√(10² − 8²) = 12 m → 120 + 6 dentro del tramo = 126 m.
    assert _match(stretch, _citable("04300001", "A", _h(0, 120, 8))) is not None
    assert _match(stretch, _citable("04300001", "A", _h(0, 120, 12))) is None
    # (b) Tramo de 40 m cubierto entero (vial encima).
    short = _match(_h(0, 40), _citable("04300001", "A", _h(-20, 60)))
    assert short is None
    # (c) A 8 m, un vial de 78 m centrado cubre 78 + 12 = 90 m (0,45).
    proximity = ShapelyLineProximityCover().lengths_near(
        [stretch], [MultiLineGeometry((_h(50, 128, 8),), 25830)], 10.0
    )
    assert proximity.any_target == pytest.approx(90.0, abs=0.2)
    assert _match(stretch, _citable("04300001", "A", _h(50, 128, 8))) is None
    # (d) Dos viales a 8 m: 48 m + 12 = 60 m (30 %) y 54 m + 12 = 66 m (33 %), separados.
    first = _citable("04300001", "Primero", _h(6, 54, 8))
    second = _citable("04300002", "Segundo", _h(106, 160, 8))
    match = _match(stretch, first, second)
    assert match is not None and match.road_name == "Segundo"
    assert match.union_covered_m == pytest.approx(126.0, abs=0.3)
    assert match.covered_m == pytest.approx(66.0, abs=0.2)
    tie_b = _citable("04300001", "B", _h(6, 54, 8))
    tie_a = _citable("04300002", "A", _h(106, 154, 8))
    tie = _match(stretch, tie_b, tie_a)
    assert tie is not None and tie.road_name == "A"
    assert tie.union_covered_m == pytest.approx(120.0, abs=0.3)
    # (e) Anillo de 150 m de radio; el tramo, centrado, queda a 50 m del anillo.
    ring = _citable("04300001", "Ronda", _ring(150.0))
    assert _match(_h(-100, 100), ring) is None
    ring_proximity = ShapelyLineProximityCover().lengths_near(
        [_h(-100, 100)], [ring.geometry], 10.0
    )
    assert ring_proximity.any_target == 0.0


# --- CA8 ----------------------------------------------------------------------------------

REFERENCE_FINGERPRINT = "6bd4fa8ef79b3e53a6f5e05996ed097ed3df74470f2431f36646f9b086db4720"


def _feature(document: dict[str, Any]) -> PublishedIndicioFeature:
    raw = document["features"][0]
    return PublishedIndicioFeature(raw["id"], raw["geometry"], raw["properties"])


def test_ca8_la_fila_informativa_no_cambia_la_huella() -> None:
    """CA8. Dada una feature con la fila informativa cuando se calcula `indicio_fingerprint`
    (`huella_indicio@1`) entonces da la misma huella que la misma feature sin la fila (las
    aprobaciones de `curated/indicios/` no caducan por la cita); cambiar el `valor` de una fila
    de trazado o de imagen sigue cambiando la huella. Se fija el valor de referencia de la
    fixture."""
    from parcel_intel.adapters.published_layers.convergence import street_citation_row

    base: Any = mutated(["type"], "FeatureCollection")
    without = indicio_fingerprint(parse_reviewable_indicio(_feature(base), INE, 0))
    assert without == REFERENCE_FINGERPRINT  # el de la fixture de #563, sin cambios
    cited = copy.deepcopy(base)
    row = street_citation_row(publish_street_citation(empty_street_layer(INE)))
    cited["features"][0]["properties"]["convergencia"]["filas"].append(row)
    assert indicio_fingerprint(parse_reviewable_indicio(_feature(cited), INE, 0)) == without
    rows = base["features"][0]["properties"]["convergencia"]["filas"]
    kinds = {r["tipo_evidencia"] for r in rows}
    for index, original in enumerate(rows):
        changed = copy.deepcopy(cited)
        target = changed["features"][0]["properties"]["convergencia"]["filas"][index]
        target["valor"] = "otro_valor" if original["valor"] != "otro_valor" else "x"
        sha = indicio_fingerprint(parse_reviewable_indicio(_feature(changed), INE, 0))
        assert sha != without, (index, original["tipo_evidencia"])
    assert "informativa" not in kinds


# --- CA9 ----------------------------------------------------------------------------------


def test_ca9_solo_el_literal_aprobado_pasa_la_barrera(
    scenario: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA9. Dado cualquier texto con una palabra vetada (`BANNED_WORDS`, p. ej. «titularidad»)
    distinto del texto aprobado exacto cuando se publica (`publicar-discrepancias`) o se arma un
    paquete (`paquete-indicios`) entonces sigue fallando; solo el literal aprobado, entero y con
    la marca vigente, pasa la barrera. Una variante del texto (una letra cambiada) falla."""
    variant = STREET_CITATION_TEXT.replace("Prueba", "Prveba")
    assert banned_words_in(STREET_CITATION_TEXT) == ("titular",)
    assert banned_words_in(without_approved_street_citation(STREET_CITATION_TEXT)) == ()
    assert banned_words_in(without_approved_street_citation(variant)) == ("titular",)
    assert banned_words_in(without_approved_street_citation("titularidad")) == ("titular",)

    # paquete-indicios, sobre el fichero publicado con la cita.
    site = scenario["site"]
    packages = tmp_path / "paquetes"
    argv = [
        "paquete-indicios",
        "--municipio",
        INE,
        "--publicado",
        str(site),
        "--salida",
        str(packages),
    ]
    with contextlib.redirect_stdout(io.StringIO()):
        assert _run(argv) == 0
    package = _load(packages / INE / f"{scenario['target']}.json")
    assert indicio_package_problems(package, "paquete") == ()
    altered = copy.deepcopy(package)
    altered["propiedades"]["convergencia"]["filas"][-1]["texto"] = variant
    assert any("palabra vetada" in p for p in indicio_package_problems(altered, "paquete"))
    other = copy.deepcopy(package)
    other["propiedades"]["etiqueta"] = "Sin titularidad conocida"
    assert any("palabra vetada" in p for p in indicio_package_problems(other, "paquete"))

    # publicar-discrepancias: una variante del texto no se publica.
    monkeypatch.setattr(citation_module, "STREET_CITATION_TEXT", variant)
    blocked = tmp_path / "site_variante"
    code, _, err = _publish(scenario, scenario["capas"], blocked)
    assert code == 1 and "callejero oficial" in err
    assert _snapshot(blocked) == {}
    monkeypatch.undo()
    # Sin marca vigente, ni el literal pasa la barrera del paquete.
    monkeypatch.setattr(citation_module, "STREET_CITATION_TEXT_VALIDATION", None)
    assert any("palabra vetada" in p for p in indicio_package_problems(package, "paquete"))


def test_ca9_el_sink_rechaza_cualquier_otra_palabra_vetada(tmp_path: Path) -> None:
    """CA9 (sink). Con la cita publicada, otra palabra vetada en el fichero sigue fallando."""
    from tests.adapters.published_layers.test_discrepancy_sink import REPO, _with_citation

    publication = _with_citation()
    publication = dataclasses.replace(publication, municipality_name="Villa del Titular")
    with pytest.raises(PublishedLayerError, match="palabras vetadas"):
        GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish([publication])
    assert list(tmp_path.iterdir()) == []


# --- CA10 ---------------------------------------------------------------------------------


def test_ca10_bloque_callejero_en_la_procedencia(scenario: dict[str, Any]) -> None:
    """CA10. Dado un municipio con indicios publicables cuando se publica entonces el
    `.procedencia.json` lleva el bloque `callejero` (método `cita_callejero@1`, umbrales usados
    con `validados: false`, procedencia de la capa con licencia, URL, fecha de descarga, sha256
    y fecha del dato, marca de los textos y recuento `tramos_con_cita`/`tramos_sin_cita`), sin
    nombres de vial, `cdvial` ni ids; la colección añade la atribución del callejero a
    `atribucion` y la fuente a `fuentes` solo si alguna feature lleva la cita."""
    features = scenario["document"]["features"]
    cited = sum(1 for f in features if _cited(f))
    assert cited >= 1
    mark = STREET_CITATION_TEXT_VALIDATION
    assert mark is not None
    block = scenario["sidecar"]["callejero"]
    assert block == {
        "metodo": "cita_callejero@1",
        "umbrales": {
            "distancia_m": 10.0,
            "fraccion_minima": 0.5,
            "longitud_minima_m": 50.0,
            "validados": False,
        },
        "fuente": {
            "origen": "callejero_madrid",
            "url": "https://example.invalid/Callejero_CM.zip",
            "fecha_descarga": "2026-12-05",
            "licencia": "CC BY 4.0 Comunidad de Madrid",
            "atribucion": STREET_DIRECTORY_ATTRIBUTION,
            "sha256": "e" * 64,
            "fecha_dato": "2026-01-28T15:00:00Z",
        },
        "aviso": STREET_CITATION_NOTICE,
        "textos": {
            "validado_por_fundador": mark.validated_by_founder.isoformat(),
            "url": mark.validation_url,
            "huella": compute_street_citation_text_hash(),
        },
        "recuento": {"tramos_con_cita": cited, "tramos_sin_cita": len(features) - cited},
    }
    text = json.dumps(block, ensure_ascii=False)
    for secret in ("Camino Sintético", "04300001", scenario["target"]):
        assert secret not in text
    assert (
        f"{INE}: callejero: {cited} tramos con cita, {len(features) - cited} sin cita"
        in (scenario["out"])
    )
    assert STREET_DIRECTORY_ATTRIBUTION in scenario["document"]["properties"]["atribucion"]
    assert STREET_DIRECTORY_ATTRIBUTION in scenario["sidecar"]["atribucion"]
    assert "callejero_madrid" in [f["origen"] for f in scenario["sidecar"]["fuentes"]]
    # Sin ninguna cita: el bloque está (con cero), pero ni la atribución ni la fuente.
    control = scenario["control_sidecar"]
    assert control["callejero"]["recuento"] == {
        "tramos_con_cita": 0,
        "tramos_sin_cita": len(scenario["control_document"]["features"]),
    }
    assert STREET_DIRECTORY_ATTRIBUTION not in control["atribucion"]
    assert (
        STREET_DIRECTORY_ATTRIBUTION not in scenario["control_document"]["properties"]["atribucion"]
    )
    assert "callejero_madrid" not in [f["origen"] for f in control["fuentes"]]


# --- CA11 ---------------------------------------------------------------------------------


def test_ca11_sin_indicios_no_se_lee_y_orden_de_los_fallos(
    scenario: dict[str, Any], tmp_path: Path
) -> None:
    """CA11. Dado un municipio sin indicios publicables cuando se publica entonces no se lee la
    capa del callejero (no falla aunque falte). Orden de los fallos: #94 → interno → tramos →
    tabla → imágenes → estado jurídico → callejero."""
    capas = tmp_path / "capas"
    shutil.copytree(FIXTURES, capas)
    shutil.rmtree(capas / "callejero_caminos")
    derived = tmp_path / "discrepancias"
    with contextlib.redirect_stdout(io.StringIO()):
        argv = ["discrepancias", "--municipio", "28045", "--entrada", str(capas)]
        assert _run([*argv, "--salida", str(derived)]) == 0
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = _run(
            [
                "publicar-discrepancias",
                "--municipio",
                "28045",
                "--entrada",
                str(derived / "publicable"),
                "--salida",
                str(tmp_path / "site"),
                "--capas",
                str(capas),
                "--interno",
                str(derived / "interno"),
            ]
        )
    assert code == 0, err.getvalue()
    assert "sin indicios publicables, no se publica: 28045" in out.getvalue()

    # Estado jurídico roto y callejero ausente: manda el estado jurídico.
    curated = tmp_path / "curated_vias"
    (curated / INE).mkdir(parents=True)
    (curated / INE / "estado_juridico.json").write_text("{roto", encoding="utf-8")
    code, _, error = _publish(scenario, capas, tmp_path / "site2", "--curated-vias", str(curated))
    assert code == 1
    assert f"ERROR {INE}: estado jurídico:" in error and "callejero" not in error
    # Imágenes que faltan antes que el callejero.
    code, _, error = _publish(
        scenario, capas, tmp_path / "site3", "--comparacion", str(tmp_path / "sin_manifiesto")
    )
    assert code == 1 and "imagenes-comparacion-indicios" in error and "callejero" not in error
    source = (ROOT / "src/parcel_intel/application/publish_discrepancies.py").read_text("utf-8")
    assert "tabla → imágenes → estado jurídico → callejero" in source


# --- CA12 ---------------------------------------------------------------------------------


def test_ca12_tramos_a_verificar_y_kit_no_cambian(scenario: dict[str, Any], tmp_path: Path) -> None:
    """CA12. Los tramos a verificar (`publicar-candidatos`, #315) y el kit de campo no cambian:
    sus ficheros salen byte a byte iguales; el kit y QField admiten la fila (va dentro de
    `convergencia`) y no la exportan."""
    # publicar-candidatos: con o sin capa del callejero (aunque un vial pase por todo).
    with_layer = tmp_path / "capas_con"
    shutil.copytree(h315.CAPAS_DIR, with_layer)
    _write_street_layer(
        with_layer,
        _road("04300009", "Camino Largo", ((440000.0, 4430000.0), (480000.0, 4450000.0))),
    )
    without_layer = tmp_path / "capas_sin"
    shutil.copytree(h315.CAPAS_DIR, without_layer)
    shutil.rmtree(without_layer / "callejero_caminos")
    first, second = tmp_path / "c1" / "site", tmp_path / "c2" / "site"
    with contextlib.redirect_stdout(io.StringIO()):
        assert h315._publicar(first, capas=with_layer) == 0
        assert h315._publicar(second, capas=without_layer) == 0
    assert _snapshot(first) == _snapshot(second) and _snapshot(first)

    # Kit y QField: con la fila en `convergencia`, la misma salida que sin ella.
    def kit(name: str, with_row: bool) -> dict[str, bytes]:
        entrada = tmp_path / name / "entrada"
        shutil.copytree(h315.KIT_FIXTURES, entrada)
        path = entrada / "discrepancias" / f"{INE}.geojson"
        document = _load(path)
        row = _rows(next(f for f in scenario["document"]["features"] if _cited(f)))[-1]
        for feature in document["features"]:
            table = copy.deepcopy(
                scenario["control_document"]["features"][0]["properties"]["convergencia"]
            )
            if with_row:
                table["filas"].append(row)
            feature["properties"]["convergencia"] = table
        path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
        salida = tmp_path / name / "salida"
        common = ["--municipio", INE, "--entrada", str(entrada), "--salida", str(salida)]
        with contextlib.redirect_stdout(io.StringIO()):
            assert _run(["publicar-kit-campo", *common]) == 0
            assert _run(["publicar-kit-campo-qfield", *common]) == 0
        return _snapshot(salida)

    with_row, without_row = kit("k1", True), kit("k2", False)
    assert with_row == without_row and with_row
    for name, content in with_row.items():
        if not name.endswith(".zip"):
            assert b"callejero" not in content.lower(), name

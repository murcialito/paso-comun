"""Historia #403 (hija de #328) — la ficha del indicio avisa de que cruza una parcelación
catalogada (ADR 0124).

Datos SINTÉTICOS: las capas de `tests/fixtures/discrepancias_publicar/entrada/` (#94) y una
capa derivada de planeamiento escrita con el escritor real de #398/#494
(`tests/fixtures/planeamiento_publicacion`) cuya parcelación catalogada cruza 100 m de los dos
indicios de la vía pecuaria de y = 4 440 600. Ids, textos, instrumentos y fechas son inventados.
CA10 (datos reales) se pasa en local: necesita `data/derived/` regenerado.
"""

import contextlib
import copy
import io
import json
import os
import shutil
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.discrepancy_files import GeoJsonDiscrepancyReportReader
from parcel_intel.adapters.shapely_geometry import ShapelyLineAreaLength
from parcel_intel.application.build_indicio_planning_contexts import (
    BuildIndicioPlanningContextsUseCase,
    IndicioPlanningContexts,
)
from parcel_intel.cli import main
from parcel_intel.domain import indicio_planning_context as planning_module
from parcel_intel.domain.geometry import Line, MultiLineGeometry, PolygonPart
from parcel_intel.domain.indicio_package import (
    PublishedIndicioFeature,
    indicio_fingerprint,
    indicio_package_problems,
    parse_reviewable_indicio,
)
from parcel_intel.domain.kit_campo import ALLOWED_PROPERTIES
from parcel_intel.domain.planning_polygon import PLANNING_LICENSE
from parcel_intel.domain.planning_zone import DerivedPlanningLayer, PlanningZone
from parcel_intel.domain.public_card import TextValidation, banned_words_in
from parcel_intel.domain.published_discrepancy import (
    indicio_livestock_trail_ids,
    published_indicio_ids,
)
from tests.fixtures.backoffice_indicios.generar import mutated
from tests.fixtures.planeamiento_publicacion import (
    CATALOGED_DETAIL,
    IDEM,
    rect,
    write_planning_layers,
    zone,
)
from tests.indicio_publication_support import (
    indicio_publication_options,
    write_no_withdrawal_signal_files,
)
from tests.network_guard import no_network
from tests.site.nodo import run_node_tests

pytestmark = pytest.mark.acceptance


@pytest.fixture(scope="module", autouse=True)
def _sin_union_por_fuente_de_contraste() -> Iterator[None]:
    """Estos fixtures traen `AUSENTE_EN_FUENTE` del mismo tramo frente a Catastro y frente al IGN,
    que con la marca del fundador se unen (historia #759, ADR 0133) y cambiarían recuentos, ids,
    textos y peso. Aquí se prueba lo de esta historia, no la unión (la cubre
    `test_historia_759.py`): se quita la marca solo en este módulo. Alcance de módulo porque el
    escenario (`scenario`) se publica una vez para todo el módulo."""
    from parcel_intel.domain import indicio_union_texts

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(indicio_union_texts, "UNION_TEXT_VALIDATION", None)
        yield


ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "discrepancias_publicar" / "entrada"
INE = "28043"
X0, Y0 = 465000.0, 4440000.0
HINT = "regenera la capa con planeamiento-municipios --sin-red"
INSTRUMENT = "NORMAS SUBSIDIARIAS SINTÉTICAS"
APPROVED = (
    "Contexto a verificar: unos {metros} m de este tramo cruzan una zona que el planeamiento "
    "municipal ({instrumento}, {año}) clasifica como parcelación catalogada; se ve en la capa "
    "«Planeamiento». La comprobación es consultar a la Comunidad de Madrid si la vía pecuaria "
    "está deslindada o si se modificó su trazado."
)
"""Texto aprobado por el fundador (issue #403, 2026-12-08), tal cual."""
BLOCK_KEYS = ["categoria", "metros_dentro", "texto", "instrumentos", "fecha_consulta"]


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


def _zones() -> dict[str, tuple[Any, ...]]:
    """Una parcelación catalogada que cruza 100 m de los indicios de y = 4 440 600 y un no
    urbanizable común sobre los de y = 4 440 300 (no cuenta)."""
    return {
        INE: (
            zone(
                "910001",
                (PolygonPart(rect(X0 + 50, Y0 + 590, 100, 40)),),
                detail=CATALOGED_DETAIL,
                instrument=INSTRUMENT,
            ),
            zone("910002", (PolygonPart(rect(X0 - 100, Y0 + 200, 400, 200)),)),
        )
    }


def _publish(
    scenario: dict[str, Any], capas: Path, site: Path, *extra: str
) -> tuple[int, str, str]:
    # Señales sintéticas de #416 con el sha256 de la capa de planeamiento de `capas` (la que
    # cada test cambia): ningún trozo se retira y el orden de los fallos de #403 no cambia.
    signals = site.parent / f"{site.name}-senales"
    write_no_withdrawal_signal_files(
        scenario["publicable"].parent / "interno",
        signals / "zona_edificada",
        signals / "planeamiento_trozos",
        capas,
        [INE],
    )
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
                "--zona-edificada",
                str(signals / "zona_edificada"),
                "--planeamiento-trozos",
                str(signals / "planeamiento_trozos"),
                "--red-ign-trozos",
                str(signals / "red_ign_trozos"),
                *extra,
            ]
        )
    return code, out.getvalue(), err.getvalue()


def _with_planning(scenario: dict[str, Any], tmp_path: Path) -> Path:
    capas = tmp_path / "capas"
    shutil.copytree(scenario["capas"], capas)
    return capas


def _edit_layer(capas: Path, change: Callable[[dict[str, Any]], None]) -> None:
    path = capas / "planeamiento" / f"{INE}.geojson"
    document = _load(path)
    change(document)
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")


@pytest.fixture(scope="module")
def scenario(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """Publica con la capa de planeamiento sintética y, de control, sin ella."""
    base = tmp_path_factory.mktemp("h403")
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
    options = indicio_publication_options(derived / "publicable", capas, work=base / "w")
    write_planning_layers(capas / "planeamiento", _zones())
    scenario: dict[str, Any] = {
        "capas": capas,
        "publicable": derived / "publicable",
        "options": options,
    }
    site = base / "site"
    code, out, err = _publish(scenario, capas, site)
    assert code == 0, err
    publicable = GeoJsonDiscrepancyReportReader(derived / "publicable").get_report(INE)
    internal = GeoJsonDiscrepancyReportReader(derived / "interno").get_report(INE)
    scenario.update(
        site=site,
        out=out,
        document=_load(site / "discrepancias" / f"{INE}.geojson"),
        sidecar=_load(site / "discrepancias" / f"{INE}.geojson.procedencia.json"),
        public_ids=[public_id for _, public_id in published_indicio_ids(publicable)],
        livestock=[
            public_id for _, public_id, _ in indicio_livestock_trail_ids(publicable, internal)
        ],
    )
    return scenario


def _blocked(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        feature["id"]: feature["properties"]["planeamiento"]
        for feature in document["features"]
        if "planeamiento" in feature["properties"]
    }


def _without_planning(document: dict[str, Any]) -> dict[str, Any]:
    clean = copy.deepcopy(document)
    for feature in clean["features"]:
        feature["properties"].pop("planeamiento", None)
    return clean


class _Layers:
    """Doble de `MunicipalPlanningLayerPort` que registra las lecturas."""

    def __init__(self, layer: DerivedPlanningLayer | Exception) -> None:
        self.layer = layer
        self.calls: list[str] = []

    def get_layer(self, municipality_code: str) -> DerivedPlanningLayer:
        self.calls.append(municipality_code)
        if isinstance(self.layer, Exception):
            raise self.layer
        return self.layer


def _zone(identifier: str, *parts: PolygonPart, catalogued: bool = True) -> PlanningZone:
    from parcel_intel.domain.planning_polygon import PlanningCategory

    return PlanningZone(
        identifier=identifier,
        category=(
            PlanningCategory.PARCELACION_CATALOGADA if catalogued else PlanningCategory.URBANO
        ),
        official_text="texto oficial sintético",
        instrument=f"INSTRUMENTO {identifier}",
        instrument_date=date(1985 + int(identifier[-1]), 1, 30),
        parts=parts,
        provenance=IDEM,
    )


def _layer(*zones: PlanningZone) -> DerivedPlanningLayer:
    return DerivedPlanningLayer(INE, "Municipio sintético", IDEM, None, zones)


def _contexts(
    layer: DerivedPlanningLayer | Exception,
    *lines: Line,
    livestock: bool = True,
    validation: TextValidation | None = planning_module.PLANNING_CONTEXT_TEXT_VALIDATION,
) -> tuple[IndicioPlanningContexts, _Layers]:
    layers = _Layers(layer)
    use_case = BuildIndicioPlanningContextsUseCase(layers, ShapelyLineAreaLength(), validation)
    features = {"r": tuple(MultiLineGeometry((line,), 25830) for line in lines)}
    result = use_case.execute(INE, features, frozenset({"r"}) if livestock else frozenset())
    return result, layers


def _h(x0: float, x1: float, y: float = 50.0) -> Line:
    return ((X0 + x0, Y0 + y), (X0 + x1, Y0 + y))


def _square(x: float, y: float, side: float) -> tuple[tuple[float, float], ...]:
    return rect(X0 + x, Y0 + y, side, side)


# --- CA1 ----------------------------------------------------------------------------------


def test_ca1_bloque_planeamiento_exacto_sin_geometria_ni_id(scenario: dict[str, Any]) -> None:
    """CA1. Dado un indicio sobre vía pecuaria cuya feature publicada (la línea del tramo o, sin
    eje, el pseudo-eje) cruza al menos `PLANNING_CONTEXT_MIN_M` (10 m) de polígonos
    `parcelacion_catalogada` de #398, y con la marca de los textos vigente, cuando se ejecuta
    `publicar-discrepancias`, entonces la feature lleva un bloque `planeamiento` con
    exactamente `categoria` (`parcelacion_catalogada`), `metros_dentro` (entero, redondeado),
    `texto`, `instrumentos` (`[{instrumento, fecha_instrumento}]`) y `fecha_consulta`, sin
    ninguna geometría de la zona, sin `texto_oficial` y sin el id (`CDID`) del polígono."""
    blocks = _blocked(scenario["document"])
    assert len(blocks) == 2, blocks
    assert set(blocks) <= set(scenario["livestock"])
    for block in blocks.values():
        assert sorted(block) == sorted(BLOCK_KEYS)
        assert block["categoria"] == "parcelacion_catalogada"
        assert block["metros_dentro"] == 100 and isinstance(block["metros_dentro"], int)
        assert block["instrumentos"] == [
            {"instrumento": INSTRUMENT, "fecha_instrumento": "1985-01-30"}
        ]
        assert block["fecha_consulta"] == IDEM.retrieved_at.isoformat()
        strings = list(_strings(block))
        assert not any("910001" in s or "910002" in s for s in strings)
        assert "texto_oficial" not in strings and CATALOGED_DETAIL not in strings
        assert not any(key in strings for key in ("geometry", "coordinates", "type"))
    assert (
        "28043: planeamiento: 2 tramos con línea, 0 por debajo de 10 m, 0 sin vía pecuaria"
        in (scenario["out"])
    )
    assert PLANNING_LICENSE in scenario["document"]["properties"]["atribucion"]


# --- CA2 ----------------------------------------------------------------------------------


def test_ca2_texto_del_bloque_y_visor_sin_composicion(
    scenario: dict[str, Any], tmp_path: Path
) -> None:
    """CA2. Dado ese bloque, el visor muestra en la ficha el `texto` del bloque tal cual, sin
    componer nada. `texto` es `render_planning_context(...)` de la plantilla
    `PLANNING_CONTEXT_TEMPLATE`, publicada solo con la marca del fundador
    `PLANNING_CONTEXT_TEXT_VALIDATION`. El visor no guarda copia del texto en `config.js`."""
    expected = APPROVED.format(metros=100, instrumento=INSTRUMENT, año="1985")
    for block in _blocked(scenario["document"]).values():
        assert block["texto"] == expected
        citations = [planning_module.PlanningInstrumentCitation(INSTRUMENT, date(1985, 1, 30))]
        assert block["texto"] == planning_module.render_planning_context(100, citations)
    mark = planning_module.PLANNING_CONTEXT_TEXT_VALIDATION
    assert mark is not None
    assert mark.validated_by_founder == date(2026, 12, 8)
    assert mark.validation_url.endswith("/issues/403#issuecomment-7514073010")
    assert planning_module.planning_context_texts_approved(mark)
    config = (ROOT / "site" / "config.js").read_text(encoding="utf-8")
    assert "parcelación catalogada" not in config and "Contexto a verificar" not in config
    result = run_node_tests("H403", tmp_path)
    assert result.returncode == 0 and result.failed == 0 and result.passed >= 4, result.output


# --- CA3 ----------------------------------------------------------------------------------


def test_ca3_sin_cruce_o_por_debajo_de_10_m_no_hay_clave(scenario: dict[str, Any]) -> None:
    """CA3. Dado un indicio que no cruza, o que cruza menos de 10 m, entonces su feature no
    lleva la clave `planeamiento` y el visor no pinta línea."""
    blocks = _blocked(scenario["document"])
    others = [f for f in scenario["document"]["features"] if f["id"] not in blocks]
    assert len(others) == 2
    for feature in others:
        assert "planeamiento" not in feature["properties"]
    layer = _layer(_zone("z1", PolygonPart(_square(0, 0, 100))))
    below, _ = _contexts(layer, _h(-50, 9.6))
    assert below.contexts == {"r": (None,)} and below.notes.below_threshold == 1
    at, _ = _contexts(layer, _h(-50, 10.4))
    (context,) = at.contexts["r"]
    assert context is not None and context.metres_inside == 10
    # El visor falla cerrado con < 10 m (tests de Node «H403 CA3»).


# --- CA4 ----------------------------------------------------------------------------------


def _replace_license(document: dict[str, Any]) -> None:
    text = json.dumps(document, ensure_ascii=False).replace(
        PLANNING_LICENSE, "Todos los derechos reservados"
    )
    document.clear()
    document.update(json.loads(text))


def test_ca4_capa_ausente_o_no_redistribuible_no_falla(
    scenario: dict[str, Any], tmp_path: Path
) -> None:
    """CA4 (ausente o no redistribuible). Dada la capa de planeamiento ausente en un municipio,
    o con una procedencia no redistribuible, entonces los indicios salen sin bloque, el resumen
    lo informa (`<ine>: planeamiento: sin capa; ejecuta planeamiento-municipios` / `… no
    redistribuible`) y el comando no falla."""
    absent = _with_planning(scenario, tmp_path / "ausente")
    shutil.rmtree(absent / "planeamiento")
    code, out, err = _publish(scenario, absent, tmp_path / "s1")
    assert code == 0, err
    assert f"{INE}: planeamiento: sin capa; ejecuta planeamiento-municipios" in out
    assert _blocked(_load(tmp_path / "s1" / "discrepancias" / f"{INE}.geojson")) == {}

    internal = _with_planning(scenario, tmp_path / "interna")
    _edit_layer(internal, _replace_license)
    code, out, err = _publish(scenario, internal, tmp_path / "s2")
    assert code == 0, err
    assert f"{INE}: planeamiento: no redistribuible" in out
    document = _load(tmp_path / "s2" / "discrepancias" / f"{INE}.geojson")
    assert _blocked(document) == {}
    assert _without_planning(scenario["document"])["features"] == document["features"]


def _not_json(path: Path) -> None:
    path.write_text("{no es json", encoding="utf-8")


@pytest.mark.parametrize("variant", ["corrupta", "anterior_494", "otro_municipio"])
def test_ca4_capa_que_no_vale_falla_sin_escribir(
    scenario: dict[str, Any], tmp_path: Path, variant: str
) -> None:
    """CA4 (no vale). Una capa que existe y no vale (corrupta, anterior a #494, de otro
    municipio) sí falla, sin escribir nada y con la pista `regenera la capa con
    planeamiento-municipios --sin-red`."""
    capas = _with_planning(scenario, tmp_path)
    path = capas / "planeamiento" / f"{INE}.geojson"
    if variant == "corrupta":
        _not_json(path)
    elif variant == "anterior_494":
        _edit_layer(capas, lambda d: d["properties"].pop("formato"))
    else:
        _edit_layer(capas, lambda d: d["properties"].update(municipio="28013"))
    site = tmp_path / "site"
    code, _, err = _publish(scenario, capas, site)
    assert code == 1
    assert "(capa planeamiento)" in err and HINT in err
    assert _snapshot(site) == {}


# --- CA5 ----------------------------------------------------------------------------------


def test_ca5_determinista_sin_red_y_bloque_de_procedencia(
    scenario: dict[str, Any], tmp_path: Path
) -> None:
    """CA5. El cálculo es determinista, sin LLM y sin red. El `.procedencia.json` añade siempre
    el bloque `planeamiento`: método, estado, umbral con `validado: false`, marca de los textos
    (o `null`), procedencia de la capa (fuente, URL, fecha de descarga, licencia, redistribución
    y atribución) y recuentos."""
    first, second = tmp_path / "a", tmp_path / "b"
    with no_network():
        assert _publish(scenario, scenario["capas"], first)[0] == 0
        assert _publish(scenario, scenario["capas"], second)[0] == 0
    assert _snapshot(first) == _snapshot(second) == _snapshot(scenario["site"])
    for module in (
        "application/build_indicio_planning_contexts.py",
        "domain/indicio_planning_context.py",
        "adapters/shapely_geometry/line_area_length.py",
    ):
        source = (ROOT / "src" / "parcel_intel" / module).read_text("utf-8").casefold()
        assert "llm" not in source and "deepseek" not in source and "requests" not in source
    mark = planning_module.PLANNING_CONTEXT_TEXT_VALIDATION
    assert mark is not None
    assert scenario["sidecar"]["planeamiento"] == {
        "metodo": "planeamiento_indicio@1",
        "estado": "disponible",
        "umbral_m": 10.0,
        "umbral_validado": False,
        "textos": {
            "validado_por_fundador": "2026-12-08",
            "url": mark.validation_url,
            "huella": mark.text_hash,
        },
        "fuente": {
            "origen": IDEM.source,
            "url": IDEM.url,
            "fecha_descarga": IDEM.retrieved_at.isoformat(),
            "licencia": PLANNING_LICENSE,
            "redistribucion": "publicable",
            "atribucion": PLANNING_LICENSE,
        },
        "recuento": {"tramos_con_linea": 2, "por_debajo_del_umbral": 0, "sin_via_pecuaria": 0},
    }


# --- CA6 ----------------------------------------------------------------------------------


def test_ca6_la_marca_vigente_casa_con_la_huella() -> None:
    """CA6 (test de la marca). Un test exige que, si la marca no es `None`, su huella sea la de
    los textos."""
    mark = planning_module.PLANNING_CONTEXT_TEXT_VALIDATION
    if mark is not None:
        assert mark.text_hash == planning_module.compute_planning_context_text_hash()


@pytest.mark.parametrize("mark", ["sin_marca", "otra_huella"])
def test_ca6_sin_marca_no_lee_la_capa_y_no_cambia_nada(
    scenario: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mark: str
) -> None:
    """CA6. Con `PLANNING_CONTEXT_TEXT_VALIDATION = None`, o con una marca cuya huella no es la
    de los textos, `publicar-discrepancias` no lee la capa de planeamiento, ninguna feature lleva
    `planeamiento`, sale con 0 y el resumen dice `<ine>: planeamiento: textos sin la marca del
    fundador (huella <sha256>); no se publica la línea`. Los indicios publicados no cambian ni un
    byte frente a `main`."""
    # Oráculo de `main`: el mismo caso de uso sin el contexto de planeamiento.
    original = main.build_publish_discrepancies_use_case

    def without_planning(*args: Any, **kwargs: Any) -> Any:
        use_case = original(*args, **kwargs)
        use_case._planning_contexts = None
        return use_case

    with monkeypatch.context() as patch:
        patch.setattr(main, "build_publish_discrepancies_use_case", without_planning)
        code, _, err = _publish(scenario, scenario["capas"], tmp_path / "main")
        assert code == 0, err
    value = (
        None
        if mark == "sin_marca"
        else TextValidation(date(2026, 12, 8), "https://example.invalid/otra", "0" * 64)
    )
    monkeypatch.setattr(planning_module, "PLANNING_CONTEXT_TEXT_VALIDATION", value)
    capas = _with_planning(scenario, tmp_path / "rota")
    _not_json(capas / "planeamiento" / f"{INE}.geojson")  # leerla fallaría
    site = tmp_path / "site"
    code, out, err = _publish(scenario, capas, site)
    assert code == 0, err
    huella = planning_module.compute_planning_context_text_hash()
    assert (
        f"{INE}: planeamiento: textos sin la marca del fundador (huella {huella}); "
        "no se publica la línea"
    ) in out
    name = f"discrepancias/{INE}.geojson"
    assert _snapshot(site)[name] == _snapshot(tmp_path / "main")[name]
    sidecar = _load(site / f"{name}.procedencia.json")
    assert sidecar["planeamiento"]["estado"] == "sin_marca"
    assert sidecar["planeamiento"]["textos"] is None and sidecar["planeamiento"]["fuente"] is None


# --- CA7 ----------------------------------------------------------------------------------


def test_ca7_sin_via_pecuaria_no_lleva_bloque_y_se_cuenta() -> None:
    """CA7. Dado un indicio que cruza la parcelación pero cuyo sujeto y contraparte no son de
    vías pecuarias (mismo criterio que el estado jurídico de #399, `indicio_livestock_trail_ids`),
    entonces no lleva bloque (la frase habla de «la vía pecuaria») y el resumen lo cuenta en
    `sin vía pecuaria`."""
    layer = _layer(_zone("z1", PolygonPart(_square(0, 0, 100))))
    result, _ = _contexts(layer, _h(-50, 150), livestock=False)
    assert result.contexts == {"r": (None,)}
    assert result.notes.without_livestock_trail == 1 and result.notes.with_block == 0
    with_trail, _ = _contexts(layer, _h(-50, 150), livestock=True)
    assert with_trail.notes.with_block == 1


# --- CA8 ----------------------------------------------------------------------------------


def test_ca8_huecos_multipoligono_y_frontera_comun() -> None:
    """CA8. Dada una fixture sintética con un polígono `parcelacion_catalogada` con un hueco
    (isla de suelo urbano) y un tramo que entra, cruza el hueco y sale, entonces `metros_dentro`
    descuenta lo que va dentro del hueco. Dado un `MultiPolygon` de dos partes que el tramo
    cruza, entonces suma las dos. Dados dos polígonos de parcelación que se tocan, entonces el
    tramo por la frontera común no cuenta dos veces (se mide contra la unión)."""

    def metres(layer: DerivedPlanningLayer, line: Line) -> int:
        result, _ = _contexts(layer, line)
        (context,) = result.contexts["r"]
        assert context is not None
        return context.metres_inside

    # Hueco: 200 m de polígono, 80 m de hueco cruzado ⇒ 120 m.
    holed = PolygonPart(_square(0, 0, 200), (_square(60, 10, 80),))
    assert metres(_layer(_zone("z1", holed)), _h(-50, 250)) == 120
    # Multipolígono: dos partes de 100 m y 50 m ⇒ 150 m, con un solo instrumento.
    multi = _layer(_zone("z1", PolygonPart(_square(0, 0, 100)), PolygonPart(_square(300, 0, 100))))
    assert metres(multi, _h(-50, 350)) == 150
    # Dos polígonos que se tocan en x = 100: el tramo por la frontera común cuenta una vez.
    touching = _layer(
        _zone("z1", PolygonPart(_square(0, 0, 100))),
        _zone("z2", PolygonPart(_square(100, 0, 100))),
    )
    border = ((X0 + 100, Y0 + 10), (X0 + 100, Y0 + 70))
    assert metres(touching, border) == 60
    assert metres(touching, _h(-50, 250)) == 200
    result, _ = _contexts(touching, _h(-50, 250))
    (context,) = result.contexts["r"]
    assert context is not None
    assert [c.instrument for c in context.instruments] == ["INSTRUMENTO z1", "INSTRUMENTO z2"]


# --- CA9 ----------------------------------------------------------------------------------


def test_ca9_sin_palabras_vetadas_y_consumidores_aceptan_la_clave(
    scenario: dict[str, Any], tmp_path: Path
) -> None:
    """CA9. Ningún texto nuevo contiene una palabra de `BANNED_WORDS` (`banned_words_in` en un
    test). El barrido de #96, `paquete-indicios` (#563) y el kit de campo (#213) aceptan la clave
    `planeamiento`: el kit y `site/gpx.js` la admiten sin exportarla y `huella_indicio@1` no
    cambia."""
    for text in planning_module.PLANNING_CONTEXT_TEXTS.values():
        assert banned_words_in(text) == ()
    assert planning_module.planning_context_text_problems() == ()
    for block in _blocked(scenario["document"]).values():
        assert banned_words_in(block["texto"]) == ()
    # Barrido de #96 y lista blanca de #85: la clave está admitida.
    from tests.acceptance.test_historia_85 import _INDICIO_PROPS
    from tests.acceptance.test_historia_94 import FEATURE_KEYS

    assert "planeamiento" in FEATURE_KEYS and "planeamiento" in _INDICIO_PROPS
    assert "planeamiento" in ALLOWED_PROPERTIES["discrepancias"]
    # paquete-indicios: la huella no cambia y el paquete no tiene problemas.
    block = next(iter(_blocked(scenario["document"]).values()))
    base: Any = mutated(["type"], "FeatureCollection")
    raw = base["features"][0]
    without = indicio_fingerprint(
        parse_reviewable_indicio(
            PublishedIndicioFeature(raw["id"], raw["geometry"], raw["properties"]), INE, 0
        )
    )
    with_block = copy.deepcopy(raw)
    with_block["properties"]["planeamiento"] = block
    item = parse_reviewable_indicio(
        PublishedIndicioFeature(with_block["id"], with_block["geometry"], with_block["properties"]),
        INE,
        0,
    )
    assert indicio_fingerprint(item) == without
    # paquete-indicios sobre lo publicado con el bloque: cada paquete pasa su lista blanca.
    packages = tmp_path / "paquetes"
    with contextlib.redirect_stdout(io.StringIO()):
        assert (
            _run(
                [
                    "paquete-indicios",
                    "--municipio",
                    INE,
                    "--publicado",
                    str(scenario["site"]),
                    "--salida",
                    str(packages),
                ]
            )
            == 0
        )
    written = [_load(p) for p in packages.rglob("*.json") if "indice" not in p.name]
    with_planning = [p for p in written if "planeamiento" in p["propiedades"]]
    assert len(with_planning) == 2
    for package in written:
        assert indicio_package_problems(package, "paquete") == ()
    # Kit de campo y QField: con el bloque, la misma salida que sin él.
    kit_fixtures = ROOT / "tests" / "fixtures" / "kit_campo" / "datos"

    def kit(name: str, with_planning: bool) -> dict[str, bytes]:
        entrada = tmp_path / name / "entrada"
        shutil.copytree(kit_fixtures, entrada)
        path = entrada / "discrepancias" / f"{INE}.geojson"
        document = _load(path)
        if with_planning:
            for feature in document["features"]:
                feature["properties"]["planeamiento"] = block
        path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
        salida = tmp_path / name / "salida"
        common = ["--municipio", INE, "--entrada", str(entrada), "--salida", str(salida)]
        with contextlib.redirect_stdout(io.StringIO()):
            assert _run(["publicar-kit-campo", *common]) == 0
            assert _run(["publicar-kit-campo-qfield", *common]) == 0
        return _snapshot(salida)

    with_kit, without_kit = kit("k1", True), kit("k2", False)
    assert with_kit == without_kit and with_kit
    # site/gpx.js: tests de Node «H403 CA9».
    result = run_node_tests("H403 CA9", tmp_path / "node")
    assert result.returncode == 0 and result.passed == 1, result.output


# --- CA10 ---------------------------------------------------------------------------------

REAL_ROOT = Path(os.environ.get("PASO_COMUN_DATOS", str(ROOT)))
REAL_INDICIOS = {"70c67d8a76453f80", "b51a5678a4bb1b67"}


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca10_datos_reales_solo_los_dos_indicios_de_colmenar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA10. `[datos reales]`, local. Regenerado el derivado de 28043 y publicado con una marca
    de prueba inyectada, solo llevan bloque features de `70c67d8a76453f80` y
    `b51a5678a4bb1b67`. Los otros 6 municipios no tienen ninguna feature con bloque. Las demás
    propiedades de cada feature no cambian ni un byte (oráculo: `git worktree` de
    `origin/main`, lección de #354). La PR anota los recuentos reales.

    Lee `data/derived/` y `curated/` de `PASO_COMUN_DATOS` (por defecto, la raíz del repo). El
    oráculo aquí es la misma publicación sin el contexto de planeamiento; la comparación con un
    `git worktree` de `origin/main` se anota en la PR."""
    derived = REAL_ROOT / "data" / "derived"
    planning = derived / "planeamiento" / f"{INE}.geojson"
    if not planning.is_file():
        pytest.skip("sin data/derived/planeamiento: CA10 se pasa en local con datos reales")
    if _load(planning)["properties"].get("formato") != "planeamiento@2":
        pytest.skip("derivado anterior a #494: regenera con planeamiento-municipios --sin-red")
    monkeypatch.chdir(REAL_ROOT)

    def publish(site: Path) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert _run(["publicar-discrepancias", "--ambito", "--salida", str(site)]) == 0
        return out.getvalue()

    original = main.build_publish_discrepancies_use_case

    def without_planning(*args: Any, **kwargs: Any) -> Any:
        use_case = original(*args, **kwargs)
        use_case._planning_contexts = None
        return use_case

    with monkeypatch.context() as patch:
        patch.setattr(main, "build_publish_discrepancies_use_case", without_planning)
        publish(tmp_path / "oraculo")
    out = publish(tmp_path / "con")
    print(out)
    indicios: set[str] = set()
    for path in sorted((tmp_path / "con" / "discrepancias").glob("*.geojson")):
        document = _load(path)
        oracle = _load(tmp_path / "oraculo" / "discrepancias" / path.name)
        assert _without_planning(document)["features"] == oracle["features"], path.name
        blocked = {
            feature["properties"]["indicio"]
            for feature in document["features"]
            if "planeamiento" in feature["properties"]
        }
        if path.stem != INE:
            assert blocked == set(), path.name
        indicios |= blocked
    assert indicios == REAL_INDICIOS

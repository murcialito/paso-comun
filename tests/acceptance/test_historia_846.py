"""Historia #846: pseudo-eje de franja con holgura y criterio de discrepancia @4 (hija A de
#838, ADR 0147). Los docstrings copian el criterio literal.

Ajustes, explicados también en la PR:

- El módulo del diseño `domain/strip_axis.py` ya existía (el eje de Voronoi del ADR 0091): el
  recorrido de piezas vive en `domain/strip_pseudo_axis.py`.
- **CA1**: un extremo de pieza en un vértice agudo (la arista vecina forma < 90° con la de la
  pieza) no tiene sección: el rayo sale del polígono nada más empezar. Ahí el extremo se
  desplaza `h` si queda a no más de la holgura del borde y, si no, se queda sobre el borde.
  Sin esa regla, el vértice de la punta del triángulo quedaba 12 m fuera.
- **CA2 / CA3**: las muestras del pseudo-eje anterior se grabaron con el código de `main`
  (`tests/fixtures/historia_846/muestras_pseudo_eje_anterior.json`) antes de tocarlo.
- **CA4** y **CA6 (b)** son la pasada local: el test `fuera_de_ci` mide los candidatos del
  directorio que se le indique (`PASO_COMUN_846_DERIVADOS`, por defecto `data/derived`) y se
  salta si siguen en @3. Las cifras van en la PR, sin identificadores.
- **CA8**: el id @3 (y los @2 y @1) del escenario se calcularon con el código de `main` antes de
  esta historia y se copian aquí.
"""

# ruff: noqa: E501
# Los docstrings copian el criterio literal y pasan de 100 columnas (lección de #284).

import dataclasses
import json
import math
import os
from pathlib import Path

import pytest

from parcel_intel.adapters.cut_candidate_files import GeoJsonCutCandidateWriter
from parcel_intel.adapters.cut_candidate_files.geojson_reader import (
    OTHER_CRITERION_MESSAGE,
)
from parcel_intel.adapters.cut_candidate_files.geojson_reader import (
    read_report as read_candidates,
)
from parcel_intel.adapters.discrepancy_files.geojson_reader import (
    DiscrepancyFileFormatError,
)
from parcel_intel.adapters.discrepancy_files.geojson_reader import (
    read_report as read_discrepancies,
)
from parcel_intel.adapters.discrepancy_files.geojson_writer import report_to_geojson_text
from parcel_intel.adapters.network_priority_files import (
    JsonNetworkPriorityWriter,
)
from parcel_intel.adapters.network_priority_files.json_reader import (
    OTHER_METHOD_MESSAGE,
)
from parcel_intel.adapters.network_priority_files.json_reader import (
    read_report as read_priority,
)
from parcel_intel.domain import discrepancy as discrepancy_module
from parcel_intel.domain.cut_candidate import MunicipalCutCandidateReport
from parcel_intel.domain.cut_method import CUT_METHOD
from parcel_intel.domain.discrepancy import (
    ComparableTrail,
    SourceRef,
    TrailRef,
    compare_trail_versions,
    legacy_trail_samples,
    trail_samples,
)
from parcel_intel.domain.discrepancy_criterion import (
    ANCESTOR_CRITERIA,
    CRITERION,
    PREVIOUS_CRITERION,
    STRIP_AXIS_CLEARANCE_M,
)
from parcel_intel.domain.discrepancy_detection import (
    criterion_label,
    detect_municipal_discrepancies,
    indicio_public_base_id,
)
from parcel_intel.domain.discrepancy_report import MunicipalDiscrepancyReport
from parcel_intel.domain.geometry import (
    Geometry,
    MultiLineGeometry,
    distance_point_to_shape,
    point_in_any_ring,
)
from parcel_intel.domain.network_priority import (
    NETWORK_PRIORITY_METHOD,
    MunicipalNetworkPriorityReport,
)
from parcel_intel.domain.strip_cover import strip_sections
from parcel_intel.domain.strip_pseudo_axis import strip_axis_pieces
from parcel_intel.ports.errors import CutCandidateFileError, NetworkPriorityFileError
from tests.trail_factories import (
    MUNICIPALITY,
    line_shape,
    make_layer,
    make_provenance,
    make_trail,
)

pytestmark = pytest.mark.acceptance
ROOT = Path(__file__).resolve().parents[2]
LEGACY = json.loads(
    (ROOT / "tests/fixtures/historia_846/muestras_pseudo_eje_anterior.json").read_text("utf-8")
)["formas"]
PILOT = ("28013", "28019", "28043", "28052", "28157", "28170", "28180")


def _shape(name: str) -> Geometry:
    rings = LEGACY[name]["anillos"]
    return Geometry(rings=tuple(tuple(tuple(p) for p in r) for r in rings), srid=25830)


def _as_lists(samples: tuple[discrepancy_module.TrailSample, ...]) -> list[list[object]]:
    return [[list(s.point), s.weight, s.part, list(s.start), list(s.end)] for s in samples]


# --- CA1 -----------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["triangulo_60x200", "rectangulo_punta_15"])
def test_ca1_ninguna_muestra_fuera_de_una_franja_con_pico(name: str) -> None:
    """CA1. Dada una franja sintética que acaba en pico agudo (triángulo de 60 m de base y 200 m de altura, y un rectángulo con una punta de 15°), cuando se calculan sus muestras con `trail_samples`, entonces ningún punto de muestra queda fuera del polígono y ningún extremo de pieza (`start`, `end`) queda a más de 1 m fuera. La tolerancia es 1 m, no los 5 m de la fuente: el fallo que se corrige es geométrico (el pseudo-eje sale de su propia franja), no de precisión de la fuente."""
    shape = _shape(name)
    samples = trail_samples(shape)
    assert samples
    for sample in samples:
        assert point_in_any_ring(sample.point, shape.rings)
        for end in (sample.start, sample.end):
            assert distance_point_to_shape(end, shape) <= STRIP_AXIS_CLEARANCE_M
    # El pseudo-eje anterior sí salía: es el fallo que se corrige.
    legacy = legacy_trail_samples(shape)
    assert max(distance_point_to_shape(s.end, shape) for s in legacy) > STRIP_AXIS_CLEARANCE_M


# --- CA2 -----------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["rectangulo_200x20", "anillo_cerrado_414", "cabecera_542"])
def test_ca2_ancho_constante_bit_a_bit(name: str) -> None:
    """CA2. Dada una franja de ancho constante (rectángulo 200 × 20 m, el anillo con lazo de la lección de #414 y una cabecera de #542), cuando se calculan las muestras, entonces son idénticas bit a bit a las de `legacy_trail_samples` (el código actual): mismo número, orden, parte, peso y coordenadas. Y para cualquier forma, `legacy_trail_samples` da exactamente lo que daba `trail_samples` antes de esta historia (test con las fixtures de `tests/domain/test_discrepancy.py`)."""
    shape = _shape(name)
    assert trail_samples(shape) == legacy_trail_samples(shape)
    assert _as_lists(trail_samples(shape)) == LEGACY[name]["muestras"]


@pytest.mark.parametrize("name", sorted(LEGACY))
def test_ca2_legacy_da_lo_de_antes_para_cualquier_forma(name: str) -> None:
    """CA2 (segunda parte): `legacy_trail_samples` da exactamente lo que daba `trail_samples` antes de esta historia."""
    assert _as_lists(legacy_trail_samples(_shape(name))) == LEGACY[name]["muestras"]


# --- CA3 -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name", ["triangulo_60x200", "rectangulo_punta_15", "punta_ca8", "varios_anillos_542"]
)
def test_ca3_no_se_descarta_ni_recorta_ninguna_muestra(name: str) -> None:
    """CA3. Dada una franja con punta, cuando se calculan sus muestras, entonces no se descarta ni se recorta ninguna: el número de muestras, su orden y su peso (y por tanto `longitud_sujeto_m`) son los de `legacy_trail_samples`; solo cambian las coordenadas de las muestras cuya sección es más estrecha que `h + STRIP_AXIS_CLEARANCE_M`. Ningún tramo queda vacío por este cambio. Lo que cambia por municipio (candidatos que cambian, desaparecen o aparecen) lo da el CA4."""
    shape = _shape(name)
    new, old = trail_samples(shape), legacy_trail_samples(shape)
    pieces = strip_axis_pieces(shape)
    assert len(new) == len(old) == len(pieces)
    assert [(s.part, s.weight) for s in new] == [(s.part, s.weight) for s in old]
    assert math.fsum(s.weight for s in new) == math.fsum(s.weight for s in old)
    changed = 0
    for sample, before, piece in zip(new, old, pieces, strict=True):
        if sample == before:
            assert not piece.moved
            continue
        changed += 1
        assert piece.moved
        reach = piece.half_width_m + STRIP_AXIS_CLEARANCE_M
        if sample.point != before.point:
            assert piece.mid_section_m is not None and piece.mid_section_m < reach
        # Un extremo movido es un punto cuya sección es estrecha (o un vértice agudo, sección 0).
        assert piece.start_offset_m < piece.half_width_m or sample.start == before.start
        assert piece.end_offset_m < piece.half_width_m or sample.end == before.end
    assert changed > 0
    # Ningún tramo queda vacío: la zona de un SOLAPE sobre la punta sigue teniendo piezas.
    ign = SourceRef("ign_red_transporte", make_provenance("ign_red_transporte"), None)
    road = ComparableTrail(TrailRef("r", ign), line_shape((-50.0, -50.0), (-40.0, -50.0)))
    via = SourceRef("via_pecuaria_oficial", make_provenance("via_pecuaria_oficial"), None)
    result = compare_trail_versions(ComparableTrail(TrailRef("v", via), shape), ign, [road])
    assert result.current is not None
    assert result.current.measurement("longitud_sujeto_m") == pytest.approx(
        math.fsum(s.weight for s in old), abs=1e-3
    )


# --- CA4 -----------------------------------------------------------------------------------


def _inside_fraction(lines: list[list[list[float]]], via: Geometry) -> float:
    inside = total = 0.0
    for line in lines:
        for a, b in zip(line, line[1:], strict=False):
            length = math.hypot(b[0] - a[0], b[1] - a[1])
            n = max(1, math.ceil(length))
            for k in range(n):
                t = (k + 0.5) / n
                p = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
                total += length / n
                if distance_point_to_shape(p, via) <= STRIP_AXIS_CLEARANCE_M:
                    inside += length / n
    return inside / total if total else 1.0


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca4_candidatos_sobre_via_dentro_de_la_via() -> None:
    """CA4. [integración, con datos locales] Dado un candidato sobre una vía pecuaria, cuando se miden sus tramos con los datos del piloto, entonces el 100 % de los candidatos tiene al menos el 90 % de su longitud dentro de la vía con 1 m de margen. El informe del desarrollador da la medida antes/después por municipio (cuántos candidatos cambian, desaparecen o aparecen; cuántos indicios cambian de tipo, de zona o desaparecen, del bloque `cambio_criterio`), sin identificadores."""
    from parcel_intel.adapters.trail_layers.geojson_reader import GeoJsonTrailLayerReader

    derived = Path(os.environ.get("PASO_COMUN_846_DERIVADOS", ROOT / "data" / "derived"))
    candidates_dir = derived / "candidatos" / "interno"
    if not candidates_dir.is_dir():
        pytest.skip("sin datos locales del piloto")
    reader = GeoJsonTrailLayerReader({"via_pecuaria_oficial": derived / "vias_pecuarias"})
    measured = 0
    for code in PILOT:
        path = candidates_dir / f"{code}.geojson"
        if not path.is_file():
            continue
        document = json.loads(path.read_text("utf-8"))
        if document["properties"]["criterio_discrepancias"] != criterion_label():
            pytest.skip(
                "candidatos aún en el criterio anterior: regenera en local (pendiente-local)"
            )
        layer = reader.get_layer("via_pecuaria_oficial", code)
        rings: dict[str, list[tuple[tuple[float, float], ...]]] = {}
        for trail in layer.trails:
            if isinstance(trail.geometry, Geometry):
                rings.setdefault(trail.identifier, []).extend(trail.geometry.rings)
        for feature in document["features"]:
            subject = feature["properties"]["trazado"]
            if subject["fuente"] != "via_pecuaria_oficial":
                continue
            via = Geometry(rings=tuple(rings[subject["id"]]), srid=25830)
            measured += 1
            assert _inside_fraction(feature["geometry"]["coordinates"], via) >= 0.9
    assert measured > 0


# --- CA5 -----------------------------------------------------------------------------------


def _report() -> MunicipalDiscrepancyReport:
    via = make_trail(
        "VP-1",
        "via_pecuaria_oficial",
        Geometry(rings=(((0.0, 0.0), (400.0, 0.0), (400.0, 30.0), (0.0, 30.0)),), srid=25830),
    )
    return detect_municipal_discrepancies(
        MUNICIPALITY,
        [make_layer("via_pecuaria_oficial", [via]), make_layer("ign_red_transporte", [])],
        [],
    )


def _report_text() -> str:
    return report_to_geojson_text(_report())


def test_ca5_informe_v3_rechazado(tmp_path: Path) -> None:
    """CA5. Dada la subida a `discrepancia_trazados@5` y `prioridad_red@2`, cuando se lee un informe de discrepancias `@3`, un fichero de candidatos con `criterio_discrepancias` distinto del actual o un fichero de prioridad `@1`, entonces se rechaza con un mensaje fijo que pide regenerar (no se mezcla). Cuidado con los tests que usan `@3` como valor «distinto» (lección de #542): tras la sustitución pasan a ser iguales y fallan como «DID NOT RAISE»."""
    assert criterion_label() == "discrepancia_trazados@5"
    assert PREVIOUS_CRITERION.version == 4  # #1033 (ADR 0176): el @3 sigue rechazándose
    text = _report_text()
    assert "discrepancia_trazados@5" in text
    good = tmp_path / "bueno.geojson"
    good.write_text(text, encoding="utf-8")
    read_discrepancies(good)
    old = tmp_path / f"{MUNICIPALITY}.geojson"
    old.write_text(text.replace("discrepancia_trazados@5", "discrepancia_trazados@3"), "utf-8")
    with pytest.raises(DiscrepancyFileFormatError, match="criterio distinto.*regenéralo"):
        read_discrepancies(old)


def _candidates(criterion_id: str) -> MunicipalCutCandidateReport:
    return MunicipalCutCandidateReport(
        municipality_code=MUNICIPALITY,
        method=CUT_METHOD,
        discrepancy_criterion_id=criterion_id,
        base_record_ids=(),
        signals=(),
        candidates=(),
    )


def test_ca5_candidatos_de_otro_criterio_rechazados(tmp_path: Path) -> None:
    """CA5. Un fichero de candidatos con `criterio_discrepancias` distinto del actual se rechaza con un mensaje fijo que pide regenerar."""
    GeoJsonCutCandidateWriter(tmp_path / "ok").write(_candidates(criterion_label()))
    assert read_candidates(tmp_path / "ok" / f"{MUNICIPALITY}.geojson").candidates == ()
    GeoJsonCutCandidateWriter(tmp_path / "v3").write(_candidates("discrepancia_trazados@3"))
    with pytest.raises(CutCandidateFileError) as error:
        read_candidates(tmp_path / "v3" / f"{MUNICIPALITY}.geojson")
    assert error.value.detail == OTHER_CRITERION_MESSAGE
    assert "regenera con `candidatos-corte`" in OTHER_CRITERION_MESSAGE


def test_ca5_prioridad_v1_rechazada(tmp_path: Path) -> None:
    """CA5. Un fichero de prioridad `@1` se rechaza con un mensaje fijo que pide regenerar."""
    assert NETWORK_PRIORITY_METHOD.version == 2
    report = MunicipalNetworkPriorityReport(
        municipality_code=MUNICIPALITY,
        method=NETWORK_PRIORITY_METHOD,
        candidates_method=CUT_METHOD,
        status="sin_datos",
        reason="sin capa de camino actual: sin fichero derivado",
        layers=(),
        boundary_provenance=None,
        priorities=(),
    )
    JsonNetworkPriorityWriter(tmp_path).write(report)
    path = tmp_path / f"{MUNICIPALITY}.json"
    read_priority(path)
    path.write_text(
        path.read_text("utf-8").replace('"prioridad_red/2"', '"prioridad_red/1"'), "utf-8"
    )
    with pytest.raises(NetworkPriorityFileError) as error:
        read_priority(path)
    assert error.value.detail == OTHER_METHOD_MESSAGE
    assert "regenera con `prioridad-red`" in OTHER_METHOD_MESSAGE


# --- CA6 -----------------------------------------------------------------------------------


def test_ca6a_republicar_con_informe_v3_no_publica(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA6. Dado un candidato o un indicio publicado o con decisión en el backoffice cuyo id cambia, cuando se republica, entonces no se republica en silencio: (a) `republicar-decisiones` con una entrada de publicación cuyo informe es `@3` deja el municipio sin publicar con su motivo fijo (test con una entrada sintética); (b) en la pasada local, el informe del desarrollador lista cuántos ids de indicio, de tramo y de candidato cambian por municipio, y cuántas revisiones de `curated/` quedan sin trasladar (el traslado es de la hija B, #838-B)."""
    from parcel_intel.cli import main
    from parcel_intel.cli.republicacion import CommandPublicationRehearsal
    from parcel_intel.domain.discrepancy_policy import redact_for_publication

    report = _report()
    entries = tmp_path / "entradas"
    for kind, version in (("interno", report), ("publicable", redact_for_publication(report))):
        directory = entries / MUNICIPALITY / "discrepancias" / kind
        directory.mkdir(parents=True)
        text = report_to_geojson_text(version)
        (directory / f"{MUNICIPALITY}.geojson").write_text(
            text.replace("discrepancia_trazados@5", "discrepancia_trazados@3"), "utf-8"
        )
    raised: list[Exception] = []
    build = main.build_publish_discrepancies_use_case

    def recording(*args: object, **kwargs: object) -> object:
        use_case = build(*args, **kwargs)  # type: ignore[arg-type]

        class _Recording:
            def execute(self, codes: list[str]) -> object:
                try:
                    return use_case.execute(codes)
                except Exception as error:
                    raised.append(error)
                    raise

        return _Recording()

    monkeypatch.setattr(main, "build_publish_discrepancies_use_case", recording)
    published = tmp_path / "site"
    published.mkdir()
    rehearsal = CommandPublicationRehearsal(entries, published, tmp_path / "sin_cache", tmp_path)
    outcome = rehearsal.rehearse(MUNICIPALITY, {})
    assert outcome.failure == "publicacion_fallida"
    assert outcome.files == {}
    assert not list(published.iterdir())
    [error] = raised
    assert isinstance(error, DiscrepancyFileFormatError)
    assert "criterio distinto de discrepancia_trazados@5" in str(error)
    assert "regenéralo" in str(error)


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca6b_recuento_de_ids_que_cambian() -> None:
    """CA6 (b). En la pasada local, el informe del desarrollador lista cuántos ids de indicio, de tramo y de candidato cambian por municipio, y cuántas revisiones de `curated/` quedan sin trasladar. El recuento lo hace la pasada local y va en la PR; aquí solo se comprueba que el informe regenerado está en @4 y lleva predecesores @3."""
    derived = Path(os.environ.get("PASO_COMUN_846_DERIVADOS", ROOT / "data" / "derived"))
    directory = derived / "discrepancias" / "interno"
    if not directory.is_dir():
        pytest.skip("sin datos locales del piloto")
    for code in PILOT:
        path = directory / f"{code}.geojson"
        if not path.is_file():
            continue
        try:
            report = read_discrepancies(path)
        except DiscrepancyFileFormatError:
            pytest.skip("informe aún en el criterio anterior: regenera en local (pendiente-local)")
        assert report.criterion_change is not None
        assert report.criterion_change.previous_criterion == "discrepancia_trazados@4"  # #1033


# --- CA7 -----------------------------------------------------------------------------------


def test_ca7_strip_cover_y_trail_samples_alineados() -> None:
    """CA7. Cuando se corre `tests/domain/test_strip_cover.py`, entonces `strip_cover` y `trail_samples` siguen dando las mismas muestras: mismo número, orden y parte, y `border + mid_offset_m·ν == sample.point` (antes `border + h·ν`)."""
    for name in sorted(LEGACY):
        shape = _shape(name)
        samples, sections, pieces = (
            trail_samples(shape),
            strip_sections(shape),
            strip_axis_pieces(shape),
        )
        assert len(samples) == len(sections) == len(pieces)
        for sample, section, piece in zip(samples, sections, pieces, strict=True):
            assert sample.part == piece.part
            if section is None:
                continue
            bx, by = section.border
            nx, ny = section.normal
            offset = piece.mid_offset_m
            assert (bx + offset * nx, by + offset * ny) == pytest.approx(sample.point, abs=1e-9)


# --- CA8 -----------------------------------------------------------------------------------

# Calculados con el código de `main` (3d087696) antes de esta historia sobre el mismo escenario
# (`_tip_report`): el id público @3 del indicio y los @2 y @1.
OLD_V3_ID = "dbd7cf6261930f26"
OLD_V2_ID = "e806fa9f36f3557f"
OLD_V1_ID = "80f1d761abe606d4"
# Desde #1033 (ADR 0176) el criterio es @5: el predecesor es el id @4 de este escenario, calculado
# con el código de `main` (f7385b0c) antes de #1033, y el @3 pasa a `predecesores_anteriores`.
OLD_V4_ID = "d5bd108453925c59"


def _tip_report() -> MunicipalDiscrepancyReport:
    ring = ((0.0, 0.0), (400.0, 0.0), (460.0, 15.0), (400.0, 30.0), (0.0, 30.0))
    via = make_trail("VP-PUNTA", "via_pecuaria_oficial", Geometry(rings=(ring,), srid=25830))
    road = make_trail("IGN-1", "ign_red_transporte", line_shape((0.0, 15.0), (200.0, 15.0)))
    return detect_municipal_discrepancies(
        MUNICIPALITY,
        [make_layer("via_pecuaria_oficial", [via]), make_layer("ign_red_transporte", [road])],
        [],
    )


def test_ca8_predecesor_es_el_id_v3_publicado() -> None:
    """CA8. Dado un sujeto franja cuyas muestras se mueven, cuando se corre `discrepancias`, entonces su `predecesor` es el id público que daba el criterio `@3` con el pseudo-eje anterior (el que está publicado) y `predecesores_anteriores` lleva los de `@2` y `@1` con el pseudo-eje anterior; `ids_anteriores` del indicio publicado contiene el id `@3` publicado. Test: el id `@3` calculado con el código anterior (copiado en la fixture) coincide con `predecesor`."""
    from parcel_intel.domain.discrepancy_policy import redact_for_publication
    from parcel_intel.domain.published_discrepancy import build_discrepancy_layer
    from tests.convergence_support import indicio_images, indicio_tables, no_axis_stretches

    report = _tip_report()
    [record] = report.records
    assert any(p.moved for p in strip_axis_pieces(_shape("punta_ca8")))
    assert record.discrepancy.criterion == CRITERION
    assert indicio_public_base_id(record.discrepancy) != OLD_V3_ID
    assert record.predecessor_public_id == OLD_V4_ID
    assert record.earlier_public_ids == (OLD_V3_ID, OLD_V2_ID, OLD_V1_ID)
    assert ANCESTOR_CRITERIA == tuple(
        dataclasses.replace(PREVIOUS_CRITERION, version=v) for v in (3, 2, 1)
    )
    named = redact_for_publication(dataclasses.replace(report, municipality_name="Sintético"))
    images, notes = indicio_images(named)
    build = build_discrepancy_layer(
        named,
        indicio_tables(named),
        images=images,
        images_notes=notes,
        stretches=no_axis_stretches(named),
    )
    assert build.publication is not None
    [item] = build.publication.content.items
    assert OLD_V3_ID in item.previous_ids and OLD_V4_ID in item.previous_ids


# --- CA9 -----------------------------------------------------------------------------------


def _count_contexts(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    calls: list[int] = []
    original = discrepancy_module._context

    def counted(*args: object, **kwargs: object) -> object:
        calls.append(1)
        return original(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(discrepancy_module, "_context", counted)
    return calls


@pytest.mark.parametrize(
    "shape",
    [
        line_shape((0.0, 0.0), (400.0, 0.0)),
        Geometry(rings=(((0.0, 0.0), (400.0, 0.0), (400.0, 30.0), (0.0, 30.0)),), srid=25830),
    ],
    ids=["linea", "franja_sin_piezas_movidas"],
)
def test_ca9_sin_piezas_movidas_el_v4_es_el_v3(
    shape: MultiLineGeometry | Geometry, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA9. Dado un sujeto línea (multilínea) o una franja sin ninguna muestra movida, cuando se corre `discrepancias`, entonces el registro `@4` es el `@3` de hoy salvo el criterio (mismas zonas, tipos, confianza y evidencia), y no se calcula dos veces el contexto."""
    if isinstance(shape, Geometry):
        assert not any(p.moved for p in strip_axis_pieces(shape))
    ign = SourceRef("ign_red_transporte", make_provenance("ign_red_transporte"), None)
    roads = [
        ComparableTrail(TrailRef("r1", ign), line_shape((0.0, 15.0), (150.0, 15.0))),
        ComparableTrail(TrailRef("r2", ign), line_shape((250.0, 25.0), (400.0, 25.0))),
    ]
    via = SourceRef("via_pecuaria_oficial", make_provenance("via_pecuaria_oficial"), None)
    calls = _count_contexts(monkeypatch)
    result = compare_trail_versions(ComparableTrail(TrailRef("v", via), shape), ign, roads)
    assert len(calls) == 1
    assert result.current is not None and result.previous is not None
    assert result.previous.criterion == PREVIOUS_CRITERION
    assert dataclasses.replace(result.previous, criterion=CRITERION) == result.current
    assert result.newly_covered_bbox is None

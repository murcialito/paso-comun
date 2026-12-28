"""Historia #459: indicios publicados por tramos sobre el eje de la vía (ADR 0097).

Escenario principal (productor → consumidor, lección de #160): el de #458
(`tests/fixtures/tramos_indicio/escenario.py`): las 7 respuestas REALES de la IDEM llenan la
caché, `vias-pecuarias-municipios` y `discrepancias` escriben la capa y el informe de Colmenar
con un camino SINTÉTICO sobre parte de la Vereda de la Mesa; después se ejecutan de verdad
`tramos-indicio`, `imagenes-comparacion-indicios` (con el `http_get` falso de #208: las
imágenes NO son reales) y `publicar-discrepancias`, sin red. En ese escenario salen 13
indicios (17 antes de #853, que quita los 4 anejos como sujeto;
#792: las dos astillas reales del límite, `2801309` y `2817001`, ya no son sujeto, y se
añade un registro SINTÉTICO sin eje de una red del IGN): 11 con eje en 13 tramos (ninguno
`muy_corto`) y 2 sin eje (1 no ordenable y el sintético, vía no pecuaria).

CA11 (dos tramos en ventanas distintas) usa un indicio SINTÉTICO de 1000 m sobre las capas de
#315 (como el CA de #456) con un fichero de tramos SINTÉTICO de dos tramos escrito con el
escritor real: la Vereda de la Mesa del escenario es `tramo_demasiado_largo` en el manifiesto.
CA5 recorre los seis motivos de #458 con informes en memoria (`tests/convergence_support.py`).
"""

import contextlib
import copy
import dataclasses
import io
import json
import re
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any, get_args

import pytest

import tests.acceptance.test_historia_316 as historia_316
from parcel_intel.adapters.discrepancy_files import GeoJsonDiscrepancyReportReader
from parcel_intel.adapters.indicio_stretch_files.json_writer import JsonIndicioStretchWriter
from parcel_intel.adapters.published_layers.discrepancy_sink import (
    STRETCH_KEYS_WITH_AXIS,
    STRETCH_KEYS_WITHOUT_AXIS,
    STRETCHES_SIDECAR_KEYS,
)
from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.application import publish_discrepancies
from parcel_intel.application.publish_discrepancies import PublishDiscrepanciesUseCase
from parcel_intel.cli import main
from parcel_intel.domain import published_stretches
from parcel_intel.domain.discrepancy_policy import redact_for_publication
from parcel_intel.domain.discrepancy_report import MunicipalDiscrepancyReport
from parcel_intel.domain.indicio_pieces import indicio_pieces
from parcel_intel.domain.indicio_stretches import (
    STRETCH_FILE_INVALID,
    STRETCH_FILE_METHOD,
    STRETCH_FILE_MISMATCH,
    STRETCH_FILE_MISSING,
    STRETCH_ID_RE,
    UNPUBLISHED_NO_AXIS_REASONS,
    IndicioStretch,
    IndicioStretches,
    MunicipalIndicioStretchReport,
    NoAxisReason,
    PieceMapping,
)
from parcel_intel.domain.kit_campo import ALLOWED_PROPERTIES
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.published_comparison import (
    NOT_AVAILABLE_TEXT,
    ComparisonNotPublishableError,
)
from parcel_intel.domain.published_discrepancy import (
    INTERNAL_MISSING,
    build_discrepancy_layer,
    published_indicio_ids,
)
from parcel_intel.domain.published_stretches import (
    PUBLISHED_FORMAT,
    SECONDARY_STRETCH_KM_WARNING,
    STRETCH_KM_WARNING,
    STRETCH_LABEL_TEMPLATE,
    STRETCH_TEXT_VALIDATION,
    STRETCH_TEXTS_NOT_APPROVED,
    compute_stretch_text_hash,
    km_text,
    public_stretch_id,
    stretch_label,
)
from tests.convergence_support import (
    FakeStretchSource,
    indicio_images,
    indicio_tables,
    no_axis_stretches,
)
from tests.fixtures.tramos_indicio import escenario as esc
from tests.indicio_comparison_support import X0, Y0, line, record, report
from tests.indicio_publication_support import (
    indicio_publication_options,
    write_empty_street_road_layers,
    write_indicio_manifests,
    write_no_withdrawal_signal_files,
)
from tests.site.nodo import _node_json, assert_node_tests_pass

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]
INE = esc.INE
NAME = "Colmenar de Oreja"
MESA_ROUTE = "vp-2804303"
HEX16 = re.compile(r"\b[0-9a-f]{16}\b")
FEATURE_KEYS = {
    "tipo",
    "etiqueta",
    "texto",
    "aviso",
    "confianza",
    "evidencia",
    "criterio",
    "descripcion_criterio",
    "aviso_omision",
    "convergencia",
    "estado_juridico",
    "imagenes_comparacion",
    "indicio",
    "ids_anteriores",
    "tramo",
    "recorrido",  # #880, ADR 0155
}
INHERITED_KEYS = FEATURE_KEYS - {
    "imagenes_comparacion",
    "indicio",
    "ids_anteriores",
    "tramo",
    "recorrido",
}
COLLECTION_KEYS = {
    "capa",
    "municipio",
    "nombre_municipio",
    "criterio",
    "aviso",
    "formato",
    "comparacion",
    "atribucion",
    "procedencia",
    "recorrido",  # #880, ADR 0155: tabla de vuelos
}
NO_AXIS_REASONS: tuple[NoAxisReason, ...] = tuple(
    reason for reason in get_args(NoAxisReason) if reason not in UNPUBLISHED_NO_AXIS_REASONS
)  # #793 y #843: esos motivos no se publican (test_historia_793, test_historia_843)


# --- Utilidades -----------------------------------------------------------------------


def _run(argv: list[str]) -> int:
    args = main._build_parser().parse_args(argv)
    code: int = args.func(args)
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


@pytest.fixture(scope="module")
def pipeline(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    base = tmp_path_factory.mktemp("h459")
    tramos = base / "tramos"
    comparacion = base / "comparacion"
    with contextlib.redirect_stdout(io.StringIO()):
        scenario = esc.build(base)
        argv = ["tramos-indicio", "--municipio", INE, "--entrada", str(scenario.interno)]
        assert _run([*argv, "--cache", str(scenario.raw), "--salida", str(tramos)]) == 0
        write_indicio_manifests(scenario.interno, comparacion, base / "cache_img", [INE])
        write_empty_street_road_layers(scenario.derived, [INE])  # sin cita (#625)
        write_no_withdrawal_signal_files(  # sin retirada (#416)
            scenario.interno,
            base / "zona_edificada",
            base / "planeamiento_trozos",
            scenario.derived,
            [INE],
        )
    return {
        "base": base,
        "raw": scenario.raw,
        "derived": scenario.derived,
        "interno": scenario.interno,
        "publicable": scenario.interno.parent / "publicable",
        "tramos": tramos,
        "comparacion": comparacion,
        "zona_edificada": base / "zona_edificada",
        "planeamiento_trozos": base / "planeamiento_trozos",
        "red_ign_trozos": base / "red_ign_trozos",
    }


def _publish_argv(p: dict[str, Path], salida: Path, **changes: Path) -> list[str]:
    options: dict[str, Path] = {
        "--entrada": p["publicable"],
        "--interno": p["interno"],
        "--comparacion": p["comparacion"],
        "--capas": p["derived"],
        "--curated-historico": p["base"] / "sin_curated_historico",
        "--cache-historico": p["base"] / "sin_cache_historico",
        "--curated-vias": p["base"] / "sin_curated_vias",
        "--tramos": p["tramos"],
        "--zona-edificada": p["zona_edificada"],
        "--planeamiento-trozos": p["planeamiento_trozos"],
        "--red-ign-trozos": p["red_ign_trozos"],
        "--salida": salida,
    }
    for key, value in changes.items():
        options["--" + key.replace("_", "-")] = value
    argv = ["publicar-discrepancias", "--municipio", INE]
    for key, path in options.items():
        argv += [key, str(path)]
    return argv


def _publish(
    p: dict[str, Path], salida: Path, capsys: pytest.CaptureFixture[str], **changes: Path
) -> tuple[int, str, str]:
    capsys.readouterr()
    code = _run(_publish_argv(p, salida, **changes))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.fixture(scope="module")
def published(pipeline: dict[str, Path], tmp_path_factory: pytest.TempPathFactory) -> Any:
    site = tmp_path_factory.mktemp("h459-site")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert _run(_publish_argv(pipeline, site)) == 0
    layer = site / "discrepancias" / f"{INE}.geojson"
    sidecar = site / "discrepancias" / f"{INE}.geojson.procedencia.json"
    return {
        "site": site,
        "out": out.getvalue(),
        "text": layer.read_text(encoding="utf-8"),
        "sidecar_text": sidecar.read_text(encoding="utf-8"),
        "document": _load(layer),
        "sidecar": _load(sidecar),
        "stretch_file": _load(pipeline["tramos"] / f"{INE}.json"),
        "ids": dict(
            published_indicio_ids(
                GeoJsonDiscrepancyReportReader(pipeline["publicable"]).get_report(INE)
            )
        ),
        "internal": GeoJsonDiscrepancyReportReader(pipeline["interno"]).get_report(INE),
    }


def _with_axis(document: dict[str, Any]) -> list[dict[str, Any]]:
    return [f for f in document["features"] if f["properties"]["tramo"]["estado"] == "con_eje"]


def _without_axis(document: dict[str, Any]) -> list[dict[str, Any]]:
    return [f for f in document["features"] if f["properties"]["tramo"]["estado"] == "sin_eje"]


def _metres(km_m: float) -> int:
    return int(km_m + 0.5)


# --- CA1 ------------------------------------------------------------------------------


def test_ca1_una_feature_por_tramo_con_km_via_tipo_y_rotulo_ordenadas(published: Any) -> None:
    """CA1. Dado un indicio publicable cuyo sujeto es una vía pecuaria con eje (según #458),
    cuando se ejecuta `publicar-discrepancias`, entonces el fichero del municipio lleva una
    feature por tramo continuo, con `tramo.km_inicio`, `tramo.km_fin`, la vía (`tramo.via`,
    `vp-…`), el tipo de discrepancia y el rótulo aprobado (`tramo.rotulo`, p. ej. «km 3,2–3,9 ·
    Cobertura parcial entre fuentes · Colmenar de Oreja»),
    y las features de tramos van ordenadas por vía,
    `km_inicio`, `km_fin` e id."""
    document = published["document"]
    stretch_file = published["stretch_file"]
    expected = sum(len(i["tramos"]) for i in stretch_file["indicios"])
    with_axis = _with_axis(document)
    # 14 antes de #792 (astilla real 2817001). Desde #904 (ADR 0160) la vía ramificada del
    # escenario tiene eje principal y un ramal, con un tramo en cada uno; desde #905 se publican
    # los dos (antes, la guarda de §10 solo publicaba el del principal).
    secondary = sum(1 for i in stretch_file["indicios"] for t in i["tramos"] if t["eje"] != 0)
    assert secondary == 1
    assert len(with_axis) == expected == 15
    for feature in with_axis:
        props = feature["properties"]
        tramo = props["tramo"]
        axis = tramo.get("eje")
        assert set(tramo) == set(STRETCH_KEYS_WITH_AXIS) | ({"eje"} if axis else set())
        assert re.fullmatch(r"vp-[0-9A-Z]{7}", tramo["via"])
        assert tramo["km_inicio"] < tramo["km_fin"]
        assert props["tipo"] in {"AUSENTE_EN_FUENTE", "DESPLAZAMIENTO", "SOLAPE"}
        start, end = round(tramo["km_inicio"] * 1000), round(tramo["km_fin"] * 1000)
        if axis is None:
            assert tramo["rotulo"] == stretch_label(start, end, props["tipo"], NAME)
            assert tramo["aviso"] == STRETCH_KM_WARNING
        else:  # #905: el ramal lleva su etiqueta y su aviso propios (ADR 0160 §6)
            assert set(axis) == {"n", "tipo", "sale_de", "km_empalme_m"}
            assert axis["tipo"] == "ramal" and axis["n"] == 1 and axis["sale_de"] == 0
            assert tramo["rotulo"].startswith(f"ramal 1 · km {km_text(start, end)[0]}–")
            assert tramo["aviso"] == SECONDARY_STRETCH_KM_WARNING
        assert tramo["longitud_m"] == end - start
    keys = [
        (
            f["properties"]["tramo"]["via"],
            (f["properties"]["tramo"].get("eje") or {"n": 0})["n"],
            f["properties"]["tramo"]["km_inicio"],
            f["properties"]["tramo"]["km_fin"],
            f["id"],
        )
        for f in with_axis
    ]
    assert keys == sorted(keys)
    # Primero todos los tramos; después los indicios sin eje.
    estados = [f["properties"]["tramo"]["estado"] for f in document["features"]]
    assert estados == sorted(estados)  # «con_eje» < «sin_eje»
    # El rótulo de la Vereda de la Mesa (SOLAPE), con el texto aprobado de #16 tal cual.
    mesa = [f for f in with_axis if f["properties"]["tramo"]["via"] == MESA_ROUTE]
    assert [f["properties"]["tramo"]["rotulo"] for f in mesa] == [
        "km 0,0–3,4 · Cobertura parcial entre fuentes · Colmenar de Oreja",
        "km 5,8–9,7 · Cobertura parcial entre fuentes · Colmenar de Oreja",
    ]
    assert STRETCH_LABEL_TEMPLATE == "km {inicio}–{fin} · {tipo} · {municipio}"
    # Km con 1 decimal; 2 o 3 solo si con 1 saldrían iguales (decisión 3 del fundador).
    assert km_text(3200, 3900) == ("3,2", "3,9")
    assert km_text(811, 843) == ("0,81", "0,84")
    assert km_text(3201, 3204) == ("3,201", "3,204")
    assert stretch_label(3200, 3900, "SOLAPE", NAME) == (
        "km 3,2–3,9 · Cobertura parcial entre fuentes · Colmenar de Oreja"
    )
    short = [f for f in with_axis if f["properties"]["tramo"]["muy_corto"]]
    # #792: el único tramo muy corto del escenario era de la astilla real 2817001 (0,02 m), que
    # ya no es sujeto; el rótulo de un tramo muy corto se comprueba con la función. Desde #905
    # el único muy corto es el del ramal (#904, unos 24 m).
    assert [f["properties"]["tramo"].get("eje", {}).get("tipo") for f in short] == ["ramal"]
    assert stretch_label(811, 843, "AUSENTE_EN_FUENTE", NAME) == (
        "km 0,81–0,84 · Trazado en una fuente y no en otra · Colmenar de Oreja"
    )
    # El resumen de la CLI.
    assert (
        f"{INE}: 12 indicios en 15 tramos (1 muy cortos); 1 sin tramos (sin_eje_via_no_pecuaria=1)"
    ) in published["out"]
    # Desde #905 ya no hay guarda: no se cuentan tramos sin publicar.
    assert "sin publicar" not in published["out"]


# --- CA2 ------------------------------------------------------------------------------


def test_ca2_un_tramo_por_zona_con_la_linea_del_tramo(published: Any) -> None:
    """CA2. Dado un indicio con trozos repetidos en los dos bordes de la franja, cuando se
    publica, entonces sale un solo tramo por zona (sin duplicados por borde) y el rótulo y la
    geometría salen de los tramos de #458 (la geometría es la línea del tramo, no los trozos).
    Con el escenario real de la Vereda de la Mesa (fixtures de #458), el indicio sale en
    tantas features como tramos da `tramos-indicio` para él, con los mismos km redondeados a
    metros."""
    internal: MunicipalDiscrepancyReport = published["internal"]
    [mesa] = [i for i in published["stretch_file"]["indicios"] if i["via"] == MESA_ROUTE]
    [record_] = [r for r in internal.records if r.record_id == mesa["indicio"]]
    pieces = indicio_pieces(record_.discrepancy.zone)
    # Una franja: sus trozos son los dos bordes del pseudo-eje (más que tramos).
    assert len(pieces) == len(mesa["trozos"]) > len(mesa["tramos"]) == 2
    public_id = published["ids"][mesa["indicio"]]
    features = [
        f for f in published["document"]["features"] if f["properties"]["indicio"] == public_id
    ]
    assert len(features) == len(mesa["tramos"])
    for feature, stretch in zip(features, mesa["tramos"], strict=True):
        tramo = feature["properties"]["tramo"]
        assert tramo["km_inicio"] == _metres(stretch["km_inicio"]) / 1000
        assert tramo["km_fin"] == _metres(stretch["km_fin"]) / 1000
        geometry = feature["geometry"]
        # Una sola línea, con los mismos vértices que la del tramo de #458 (sin simplificar).
        coordinates = (
            geometry["coordinates"]
            if geometry["type"] == "LineString"
            else geometry["coordinates"][0]
        )
        assert geometry["type"] == "LineString" or len(geometry["coordinates"]) == 1
        assert len(coordinates) == len(stretch["geometria"])
    # Ningún tramo se repite: un id de feature por tramo en todo el fichero.
    ids = [f["id"] for f in published["document"]["features"]]
    assert len(ids) == len(set(ids))


def _predecessors(published: Any) -> dict[str, list[str]]:
    """Id público del indicio → [su predecesor @2, su predecesor @1] sin los que no hay
    (historia #542, ADR 0102 §6; historia #703, ADR 0126 §5)."""
    internal: MunicipalDiscrepancyReport = published["internal"]
    by_record = {record.record_id: record for record in internal.records}
    found: dict[str, list[str]] = {}
    for record_id, public in published["ids"].items():
        record = by_record[record_id]
        predecessor = record.predecessor_public_id
        chain = [predecessor] if predecessor is not None else []
        found[public] = [*chain, *record.earlier_public_ids]
    return found


# --- CA3 ------------------------------------------------------------------------------


def test_ca3_ids_anteriores_indicio_id_de_tramo_y_bloque_tramos(published: Any) -> None:
    """CA3. Dado un indicio que hoy se publica con id público `P` (ADR 0044 §3) y que pasa a
    tramos, cuando se publica, entonces cada feature de sus tramos lleva `ids_anteriores: [P]`
    e `indicio: P`, su id es el id público de tramo (16 hexadecimales, ver Diseño §3) y el
    `.procedencia.json` lo resume en su bloque `tramos` (recuentos y regla, sin listas de
    ids); ningún `record_id`, id `ti-…`, `candidate_id` ni dato de Catastro sale en ese bloque
    ni en ninguna feature."""
    public_ids = set(published["ids"].values())
    predecessors = _predecessors(published)
    for feature in _with_axis(published["document"]):
        props = feature["properties"]
        tramo = props["tramo"]
        assert props["indicio"] in public_ids
        # #542 y #703 (ADR 0102 §6, ADR 0126 §5): tras el id del indicio, los del mismo indicio
        # con los criterios @2 y @1.
        assert props["ids_anteriores"] == [props["indicio"], *predecessors[props["indicio"]]]
        assert re.fullmatch(r"[0-9a-f]{16}", feature["id"])
        start, end = round(tramo["km_inicio"] * 1000), round(tramo["km_fin"] * 1000)
        key = tramo["via"] if "eje" not in tramo else f"{tramo['via']}~{tramo['eje']['n']}"
        assert feature["id"] == public_stretch_id(props["indicio"], key, start, end)
        assert feature["id"] not in public_ids
    block = published["sidecar"]["tramos"]
    assert set(block) == {*STRETCHES_SIDECAR_KEYS, "tramos_ejes_secundarios"}
    assert block["tramos_ejes_secundarios"] == 1  # #905: solo se escribe si hay alguno
    assert block["formato"] == PUBLISHED_FORMAT == "indicios_por_tramo@1"
    assert block["metodo"] == "tramos_indicio@4"
    assert block["metodo_eje"] == "eje_franja_voronoi@2"  # #904 (ADR 0160)
    assert block["id_publico"] == "tramo_publico@1"
    assert block["umbrales"]["nota"] == "valores iniciales no validados"
    assert (block["indicios_con_tramos"], block["tramos"], block["muy_cortos"]) == (
        12,
        15,
        1,
    )  # #792: sin la astilla real con eje 2817001 (era uno muy corto); #904: +1 indicio y +1
    # tramo (el principal de la vía ramificada); #905: +1 tramo, el del ramal, que es muy corto
    assert block["indicios_sin_tramos"] == {
        # `sin_eje_no_ordenable`: 2 antes de #792 (la 2801309 es astilla real) y 1 hasta #904
        # (la vía ramificada ya tiene eje).
        "sin_eje_via_no_pecuaria": 1,  # el registro SINTÉTICO del escenario (#792)
    }
    # 11 ids de indicio con eje (12 antes de #792) y, desde #542, el predecesor de cada indicio
    # publicado (con y sin eje); desde #703, el @2 y el @1; desde #846, el @3, el @2 y el @1.
    # Desde #904, 12 con eje. Desde #1033, el @4, el @3, el @2 y el @1.
    assert block["ids_anteriores"] == 12 + sum(len(p) for p in predecessors.values()) == 60
    block_text = json.dumps(block, ensure_ascii=False)
    assert HEX16.search(block_text) is None and STRETCH_ID_RE.search(block_text) is None
    internal: MunicipalDiscrepancyReport = published["internal"]
    for text in (published["text"], published["sidecar_text"]):
        assert STRETCH_ID_RE.search(text) is None
        for record_ in internal.records:
            assert record_.record_id not in text
        assert CADASTRAL_REFERENCE_RE.search(text) is None
    assert "candidate" not in published["text"]


# --- CA4 ------------------------------------------------------------------------------


def test_ca4_enlaces_antiguos_con_sufijo_y_nuevos_en_el_visor(tmp_path: Path) -> None:
    """CA4. Dado un enlace `?municipio=&tramo=` con un id antiguo (#185) —también uno con
    sufijo de colisión `-2`—, cuando se abre el visor con los ficheros nuevos, entonces abre
    el primer tramo, en el orden del fichero (el de menor km), cuyo `ids_anteriores` lo
    contiene, y reescribe el enlace con el id nuevo; con un id nuevo abre su tramo; con uno que
    no está en ningún sitio sigue diciendo «Ese tramo ya no está publicado en este
    municipio.». Un fichero del formato anterior (sin `ids_anteriores`) se sigue leyendo igual.

    Tests de Node `H459 CA4` (`tests/site/visor.test.mjs`) con el controlador y dobles."""
    assert_node_tests_pass("H459 CA4", tmp_path, minimum=5)


# --- CA5 ------------------------------------------------------------------------------


def test_ca5_indicios_sin_eje_del_escenario_salen_como_hoy(published: Any) -> None:
    """CA5. Dado un indicio sin eje (cualquier motivo de #458: vía no pecuaria, anejo, tipo
    desconocido, sin geometría, no ordenable con su detalle, sin tramos sobre el eje), cuando
    se publica, entonces sale como hoy (una feature, id = su id público, geometría = su zona),
    con `indicio` igual a su id, `ids_anteriores: []` y `tramo: {"estado": "sin_eje", "via",
    "motivo", "detalle"}` con el motivo cerrado de #458; no se rompe el fichero ni el resumen."""
    by_record = {i["indicio"]: i for i in published["stretch_file"]["indicios"]}
    public_to_record = {public: record_id for record_id, public in published["ids"].items()}
    without = _without_axis(published["document"])
    predecessors = _predecessors(published)
    assert len(without) == 1  # eran 6 antes de #853 (4 anejos) y 2 hasta #904 (ramificado)
    for feature in without:
        props = feature["properties"]
        assert feature["id"] == props["indicio"]
        # #542 y #703: sin eje, solo los ids del mismo indicio con @2 y @1, si los hay.
        assert props["ids_anteriores"] == predecessors[feature["id"]]
        entry = by_record[public_to_record[feature["id"]]]
        assert props["tramo"] == {
            "estado": "sin_eje",
            "via": entry["via"],
            "motivo": entry["motivo"],
            "detalle": entry["detalle"],
        }
        assert set(props["tramo"]) == set(STRETCH_KEYS_WITHOUT_AXIS)
        if props["tramo"]["motivo"] == "sin_eje_via_no_pecuaria":
            assert feature["geometry"]["type"] == "MultiLineString"  # zona SINTÉTICA de líneas
        else:
            assert feature["geometry"]["type"] in {"Polygon", "MultiPolygon"}  # la zona (franja)
    detalles = sorted(str(f["properties"]["tramo"]["detalle"]) for f in without)
    # #792: sin `partes_no_encadenables` (la 2801309 real es astilla; ese detalle se prueba en
    # memoria en #458 CA5); el sintético no tiene detalle. Sin `ramificado` desde #904.
    assert detalles == ["None"]


@pytest.mark.parametrize("reason", NO_AXIS_REASONS)
def test_ca5_cualquier_motivo_de_458_se_publica_con_su_zona(reason: NoAxisReason) -> None:
    """CA5 (los seis motivos cerrados de #458, con informes en memoria)."""
    rep = redact_for_publication(
        report(record("00000000000004b1", line(X0, Y0, 300.0), subject_trail_id="VP-SINT-1"))
    )
    images, notes = indicio_images(rep)
    stretches = {
        rid: dataclasses.replace(entry, no_axis_reason=reason, route_id="vp-2804303")
        for rid, entry in no_axis_stretches(rep).items()
    }
    build = build_discrepancy_layer(
        rep, indicio_tables(rep), images=images, images_notes=notes, stretches=stretches
    )
    assert build.publication is not None
    (item,) = build.publication.content.items
    ((_, public_id),) = published_indicio_ids(rep)
    assert (item.public_id, item.indicio_id, item.previous_ids) == (public_id, public_id, ())
    assert item.zone == rep.records[0].discrepancy.zone
    assert item.placement.reason == reason  # type: ignore[union-attr]
    assert build.publication.stretch_notes.indicios_without_stretches == ((reason, 1),)


# --- CA6 ------------------------------------------------------------------------------


def test_ca6_ficha_tabla_y_estado_juridico_heredados_del_indicio(published: Any) -> None:
    """CA6. Dado cada tramo publicado, entonces conserva la ficha de #16, la tabla de
    convergencia de #316 y el estado jurídico de #399 **heredados del indicio** (mismos bytes
    que en la feature de su indicio), y el `.procedencia.json` mantiene sus bloques actuales
    sin repetir fuentes ni disposiciones."""
    by_indicio: dict[str, list[dict[str, Any]]] = {}
    for feature in published["document"]["features"]:
        by_indicio.setdefault(feature["properties"]["indicio"], []).append(feature)
    multi = [features for features in by_indicio.values() if len(features) > 1]
    # La Vereda de la Camera, la Vereda de la Mesa y la vía ramificada de #904, que desde #905
    # publica su tramo del principal y el de su ramal (ADR 0160 §6).
    assert len(multi) == 3
    for features in by_indicio.values():
        inherited = {
            json.dumps({k: f["properties"].get(k) for k in INHERITED_KEYS}, sort_keys=True)
            for f in features
        }
        assert len(inherited) == 1
        for feature in features:
            if "km_inicio" in feature["properties"]["tramo"]:
                # Un tramo con eje es de una vía pecuaria (un anejo no aporta elemento).
                assert "estado_juridico" in feature["properties"]
    sidecar = published["sidecar"]
    for block in ("fuentes", "convergencia", "imagenes_comparacion", "estado_juridico"):
        assert block in sidecar
    fuentes = [json.dumps(f, sort_keys=True) for f in sidecar["fuentes"]]
    assert len(fuentes) == len(set(fuentes))
    dispositions = [
        json.dumps(d, sort_keys=True) for d in sidecar["estado_juridico"].get("disposiciones", [])
    ]
    assert len(dispositions) == len(set(dispositions))


# --- CA7 ------------------------------------------------------------------------------


def _first_with(data: dict[str, Any], count: int) -> dict[str, Any]:
    found: dict[str, Any] = next(i for i in data["indicios"] if len(i["tramos"]) >= count)
    return found


def _mutations() -> dict[str, tuple[Callable[[dict[str, Any]], None], str]]:
    def set_(path: tuple[str, ...], value: Any) -> Callable[[dict[str, Any]], None]:
        def change(data: dict[str, Any]) -> None:
            target = data
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value

        return change

    def swap(data: dict[str, Any]) -> None:
        data["indicios"][0], data["indicios"][1] = data["indicios"][1], data["indicios"][0]

    def drop_piece(data: dict[str, Any]) -> None:
        data["indicios"][0]["trozos"].pop()

    def first(key: str, value: Any) -> Callable[[dict[str, Any]], None]:
        def change(data: dict[str, Any]) -> None:
            data["indicios"][0][key] = value

        return change

    def km_not_increasing(data: dict[str, Any]) -> None:
        # #904 (ADR 0160): dos tramos del mismo eje; en ejes distintos los km pueden repetirse.
        tramos = next(
            i["tramos"]
            for i in data["indicios"]
            if len(i["tramos"]) >= 2 and i["tramos"][0]["eje"] == i["tramos"][1]["eje"]
        )
        tramos[1]["km_inicio"] = tramos[0]["km_inicio"]

    def km_reversed(data: dict[str, Any]) -> None:
        tramo = _first_with(data, 1)["tramos"][0]
        tramo["km_inicio"], tramo["km_fin"] = tramo["km_fin"], tramo["km_inicio"]

    def repeated_id(data: dict[str, Any]) -> None:
        tramos = _first_with(data, 2)["tramos"]
        tramos[1]["id"] = tramos[0]["id"]

    def bad_id(data: dict[str, Any]) -> None:
        _first_with(data, 1)["tramos"][0]["id"] = "ti-XYZ"

    def dangling(data: dict[str, Any]) -> None:
        indicio = _first_with(data, 1)
        piece = next(p for p in indicio["trozos"] if p["tramo"] is not None)
        piece["tramo"] = "ti-" + "0" * 16

    def reason_and_stretches(data: dict[str, Any]) -> None:
        _first_with(data, 1)["motivo"] = "sin_tramos_sobre_eje"

    return {
        "otro metodo": (set_(("metodo",), "tramos_indicio@1"), STRETCH_FILE_METHOD),
        "otro metodo de eje": (set_(("metodo_eje",), "otro_eje@1"), STRETCH_FILE_METHOD),
        "otros umbrales": (set_(("umbrales", "hueco_fusion_m"), 30.0), STRETCH_FILE_METHOD),
        "otro municipio": (set_(("municipio",), "28013"), STRETCH_FILE_MISMATCH),
        "otro criterio": (
            set_(("informe_discrepancias", "criterio"), "discrepancia_trazados@9"),
            STRETCH_FILE_MISMATCH,
        ),
        "otra secuencia": (swap, STRETCH_FILE_MISMATCH),
        "otro numero de trozos": (drop_piece, STRETCH_FILE_MISMATCH),
        "otro tipo": (first("tipo", "DESPLAZAMIENTO"), STRETCH_FILE_MISMATCH),
        "otra contraparte": (first("fuente_contraparte", "catastro_vt"), STRETCH_FILE_MISMATCH),
        "km no crecientes": (km_not_increasing, STRETCH_FILE_INVALID),
        "km al reves": (km_reversed, STRETCH_FILE_INVALID),
        "id repetido": (repeated_id, STRETCH_FILE_INVALID),
        "id fuera de forma": (bad_id, STRETCH_FILE_INVALID),
        "trozo a tramo inexistente": (dangling, STRETCH_FILE_INVALID),
        "motivo y tramos a la vez": (reason_and_stretches, STRETCH_FILE_INVALID),
    }


def _assert_failed(code: int, err: str, site: Path, reason: str) -> None:
    assert code == 1, err
    assert f"ERROR {INE}: tramos de indicio: {reason}" in err.splitlines(), err
    assert "tramos-indicio" in reason
    for line_ in err.splitlines():
        if line_.startswith("ERROR"):
            assert HEX16.search(line_) is None and STRETCH_ID_RE.search(line_) is None, line_
    assert _snapshot(site) == {}


@pytest.mark.parametrize("case", sorted(_mutations()))
def test_ca7_fichero_de_tramos_que_no_corresponde_o_no_valido(
    case: str, pipeline: dict[str, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA7. Dado un fichero resultante de más de 3.000.000 bytes, un fichero de tramos
    ausente, ilegible, de otro método o que no corresponde al informe interno (otro municipio o
    criterio, otra secuencia de `record_id`, otro número de trozos en un indicio, otro tipo o
    contraparte), o un indicio con tramos no válidos (km no crecientes, id repetido o fuera de
    forma, trozo que apunta a un tramo inexistente, motivo y tramos a la vez), cuando se
    publica, entonces sale con 1 y no escribe nada, con un motivo fijo `ERROR <ine>: tramos de
    indicio: <motivo>` que nombra `tramos-indicio` y no lleva ningún id interno; un municipio
    sin indicios publicables sigue saliendo como vacío sin leer el fichero de tramos."""
    change, reason = _mutations()[case]
    data = _load(pipeline["tramos"] / f"{INE}.json")
    change(data)
    tramos = tmp_path / "tramos"
    tramos.mkdir()
    (tramos / f"{INE}.json").write_text(json.dumps(data), encoding="utf-8")
    site = tmp_path / "site"
    code, _, err = _publish(pipeline, site, capsys, tramos=tramos)
    _assert_failed(code, err, site, reason)


def test_ca7_fichero_ausente_o_ilegible(
    pipeline: dict[str, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA7 (ausente e ilegible)."""
    site = tmp_path / "site"
    code, _, err = _publish(pipeline, site, capsys, tramos=tmp_path / "no_existe")
    _assert_failed(code, err, site, STRETCH_FILE_MISSING)
    assert STRETCH_FILE_MISSING == "sin fichero de tramos; ejecuta tramos-indicio"
    broken = tmp_path / "roto"
    broken.mkdir()
    for content in ("{", json.dumps({"municipio": INE}), "[]"):
        (broken / f"{INE}.json").write_text(content, encoding="utf-8")
        code, _, err = _publish(pipeline, site, capsys, tramos=broken)
        _assert_failed(code, err, site, STRETCH_FILE_INVALID)


def test_ca7_por_encima_de_3_000_000_bytes_falla_y_no_escribe(
    pipeline: dict[str, Path],
    published: Any,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA7 (peso), con el umbral inyectado bajo: el sink mide el texto final."""
    assert main.PUBLISH_SIZE_THRESHOLD_BYTES == 3_000_000
    size = len(published["text"].encode("utf-8"))
    real = main.build_publish_discrepancies_use_case

    def small(*args: Any, **kwargs: Any) -> Any:
        kwargs["size_threshold_bytes"] = size - 1
        return real(*args, **kwargs)

    monkeypatch.setattr(main, "build_publish_discrepancies_use_case", small)
    site = tmp_path / "site"
    code, _, err = _publish(pipeline, site, capsys)
    assert code == 1
    assert f"pesa {size} bytes, por encima del umbral de {size - 1}" in err
    assert _snapshot(site) == {}
    use_case = real(
        pipeline["publicable"],
        pipeline["interno"],
        pipeline["comparacion"],
        tmp_path / "otro",
        pipeline["derived"],
        main.build_historic_coverage_source(tmp_path / "nada", tmp_path / "nada"),
        tmp_path / "sin_curated_vias",
        size_threshold_bytes=size - 1,
        stretches_dir=pipeline["tramos"],
        built_zone_dir=pipeline["zona_edificada"],
        planning_stretches_dir=pipeline["planeamiento_trozos"],
        road_crossings_dir=pipeline["red_ign_trozos"],
    )
    with pytest.raises(PublishedLayerError):
        use_case.execute([INE])
    assert _snapshot(tmp_path / "otro") == {}


class _Reports:
    def __init__(self, value: MunicipalDiscrepancyReport) -> None:
        self.value = value
        self.calls: list[str] = []

    def get_report(self, municipality_code: str) -> MunicipalDiscrepancyReport:
        self.calls.append(municipality_code)
        return self.value


class _Untouchable:
    """Doble que falla si se usa: un municipio vacío no lee nada más."""

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"no se debía usar ({name})")


def test_ca7_municipio_sin_indicios_publicables_no_lee_el_fichero_de_tramos() -> None:
    """CA7 (municipio vacío): sale como vacío sin leer el fichero de tramos."""
    empty = MunicipalDiscrepancyReport(INE, "discrepancia_trazados@5", (), (), True, NAME)
    stretches = FakeStretchSource()
    internal = _Reports(empty)
    use_case = PublishDiscrepanciesUseCase(
        _Reports(empty),
        _Untouchable(),
        internal_reports=internal,
        convergence=_Untouchable(),  # type: ignore[arg-type]
        legal_statuses=_Untouchable(),  # type: ignore[arg-type]
        comparisons=_Untouchable(),
        series=_Untouchable(),
        stretches=stretches,
        street_citations=_Untouchable(),  # type: ignore[arg-type]
    )
    result = use_case.execute([INE])
    assert result.empty == (INE,) and result.failures == ()
    assert stretches.calls == [] and internal.calls == []


# --- CA8 ------------------------------------------------------------------------------


def test_ca8_lista_blanca_por_nivel_y_patrones(published: Any) -> None:
    """CA8. Dado el resultado completo, entonces no contiene propietarios, referencias
    catastrales, `record_id`, ids `ti-…`, `candidate_id` ni geometría de parcela (test de lista
    blanca de claves por nivel y de patrones), y ni el informe interno de discrepancias ni el
    de tramos se publican."""
    document = published["document"]
    assert set(document) == {"type", "properties", "features"}
    assert set(document["properties"]) == COLLECTION_KEYS
    assert document["properties"]["formato"] == PUBLISHED_FORMAT
    for feature in document["features"]:
        assert set(feature) == {"type", "id", "geometry", "properties"}
        assert set(feature["properties"]) <= FEATURE_KEYS
        tramo = feature["properties"]["tramo"]
        keys = STRETCH_KEYS_WITH_AXIS if tramo["estado"] == "con_eje" else STRETCH_KEYS_WITHOUT_AXIS
        assert set(tramo) - {"eje"} == set(keys)  # `eje` solo en un eje secundario (#905)
        assert feature["geometry"]["type"] in {
            "LineString",
            "MultiLineString",
            "Polygon",
            "MultiPolygon",
        }
    assert set(published["sidecar"]["tramos"]) - {"tramos_ejes_secundarios"} == set(
        STRETCHES_SIDECAR_KEYS
    )
    internal: MunicipalDiscrepancyReport = published["internal"]
    record_ids = [r.record_id for r in internal.records]
    for name, content in _snapshot(published["site"]).items():
        text = content.decode("utf-8")
        assert CADASTRAL_REFERENCE_RE.search(text) is None, name
        assert PARCEL_LOCATOR_RE.search(text) is None, name
        assert STRETCH_ID_RE.search(text) is None, name
        assert re.search(r"titular|propietari|candidate_id|refcat", text, re.IGNORECASE) is None
        for record_id in record_ids:
            assert record_id not in text, name
    assert sorted(_snapshot(published["site"])) == [
        "discrepancias/28043.geojson",
        "discrepancias/28043.geojson.procedencia.json",
        "indice.json",
        "indice.json.procedencia.json",
    ]


# --- CA9 ------------------------------------------------------------------------------


def test_ca9_reproducible_byte_a_byte(
    pipeline: dict[str, Path], published: Any, tmp_path: Path
) -> None:
    """CA9. Dada la misma entrada, cuando se ejecuta dos veces, entonces los bytes son
    idénticos (reproducible, sin fecha de generación nueva)."""
    site = tmp_path / "otra"
    with contextlib.redirect_stdout(io.StringIO()):
        assert _run(_publish_argv(pipeline, site)) == 0
        assert _run(_publish_argv(pipeline, site)) == 0
    assert _snapshot(site) == _snapshot(published["site"])


# --- CA10 -----------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca10_pasada_real_del_ambito(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CA10. [integración, local] La pasada real sobre los 7 municipios (`tramos-indicio
    --ambito` → `imagenes-comparacion-indicios --ambito` → `publicar-discrepancias --ambito`)
    se hace en local y se anota en REGISTRY.md y en el ADR: por municipio, features, tramos,
    `muy_corto`, indicios sin eje por motivo, tramos sin ventana de imagen y bytes del fichero;
    queda fuera de CI.

    En local (pendiente-local), tras `tramos-indicio --ambito` e `imagenes-comparacion-indicios
    --ambito` sobre `data/`: `uv run pytest -m "acceptance and integration"
    tests/acceptance/test_historia_459.py -k ca10 -s`; se anota la salida en el ADR 0097 y en
    REGISTRY.md («Indicios por tramos»)."""
    data = ROOT / "data" / "derived"
    if not (data / "tramos_indicio" / "interno" / f"{INE}.json").exists():
        pytest.skip("pendiente-local: falta data/derived/tramos_indicio/interno")
    site = tmp_path / "site"
    argv = ["publicar-discrepancias", "--ambito", "--salida", str(site)]
    capsys.readouterr()
    code = _run(argv)
    captured = capsys.readouterr()
    print(captured.out)
    print(captured.err)
    assert code == 0, captured.err
    for path in sorted((site / "discrepancias").glob("*.geojson")):
        document = _load(path)
        features = document["features"]
        with_axis = _with_axis(document)
        without = _without_axis(document)
        reasons: dict[str, int] = {}
        for feature in without:
            motivo = feature["properties"]["tramo"]["motivo"]
            reasons[motivo] = reasons.get(motivo, 0) + 1
        no_window = sum(
            1 for f in features if not f["properties"]["imagenes_comparacion"]["ventanas"]
        )
        print(
            f"{path.stem}: features={len(features)} tramos={len(with_axis)} "
            f"muy_corto={sum(1 for f in with_axis if f['properties']['tramo']['muy_corto'])} "
            f"sin_eje={reasons} sin_ventana={no_window} bytes={path.stat().st_size}"
        )
        assert path.stat().st_size <= 3_000_000


# --- CA11 -----------------------------------------------------------------------------

TWO_WINDOWS_ID = "00000000000004c1"  # 1000 m: tres ventanas en el manifiesto (#456)
TOO_LONG_ID = "00000000000004c2"  # 3000 m: tramo_demasiado_largo


def _synthetic_stretch(index: int, start: float, end: float, y: float = Y0) -> IndicioStretch:
    return IndicioStretch(
        stretch_id=f"ti-{index:016x}",
        km_start=start,
        km_end=end,
        length_m=end - start,
        too_short=end - start < 50.0,
        municipality_code=INE,
        route_municipalities=(INE,),
        line=((X0 + start, y), (X0 + end, y)),
    )


def _write_synthetic_stretches(
    base: Path, record_id: str, stretches: tuple[IndicioStretch, ...]
) -> None:
    """Fichero de tramos SINTÉTICO (escritor real) con `stretches` para el único indicio."""
    internal = GeoJsonDiscrepancyReportReader(base / "interno").get_report(INE)
    ((record_,),) = ([r for r in internal.records if r.record_id == record_id],)
    discrepancy = record_.discrepancy
    pieces = indicio_pieces(discrepancy.zone)
    entry = IndicioStretches(
        record_id=record_id,
        kind=discrepancy.kind,
        counterpart_source=discrepancy.counterpart_source.kind,
        route_id="vp-2899901",
        no_axis_reason=None,
        no_axis_detail=None,
        stretches=stretches,
        pieces=tuple(
            PieceMapping(
                k, 1.0, stretches[0].stretch_id, tuple(s.stretch_id for s in stretches[1:]), None
            )
            for k in range(len(pieces))
        ),
    )
    shutil.rmtree(base / "tramos_indicio")
    JsonIndicioStretchWriter(base / "tramos_indicio").write(
        MunicipalIndicioStretchReport(INE, internal.criterion_id, (entry,), (), ())
    )


def test_ca11_cada_tramo_su_ventana(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CA11. Dado un tramo, cuando se eligen sus imágenes «antes y ahora», entonces la ventana
    es la del manifiesto del indicio con mayor longitud **del tramo** dentro de ella (mismas
    reglas de ADR 0092: preferir las que tienen las dos épocas; empate, la primera del
    manifiesto); un tramo que no cae en ninguna ventana sale sin ventana y con «Imagen no
    disponible»; un indicio `tramo_demasiado_largo` deja todos sus tramos sin ventana. Caso no
    trivial obligatorio: un indicio con dos tramos que caen en ventanas distintas da ventanas
    distintas."""
    base = historia_316._write_pair(
        tmp_path / "dos",
        report(record(TWO_WINDOWS_ID, line(X0, Y0, 1000.0), subject_trail_id="VP-SINT-1")),
    )
    options = indicio_publication_options(base / "publicable", historia_316.CAPAS_315)
    manifest = _load(base / "comparacion_indicios" / f"{INE}.json")
    (tramo_manifest,) = manifest["tramos"]
    windows = tramo_manifest["ventanas"]
    assert len(windows) == 3
    # Dos tramos (uno al principio, otro al final) y uno fuera de toda ventana (a 5 km).
    stretches = (
        _synthetic_stretch(1, 0.0, 200.0),
        _synthetic_stretch(2, 800.0, 1000.0),
        _synthetic_stretch(3, 5000.0, 5100.0, y=Y0 + 5000.0),
    )
    _write_synthetic_stretches(base, TWO_WINDOWS_ID, stretches)
    site = tmp_path / "site"
    capsys.readouterr()
    assert historia_316._publicar(base, site, capas=historia_316.CAPAS_315, options=options) == 0
    document = _load(site / "discrepancias" / f"{INE}.geojson")
    by_km = {f["properties"]["tramo"]["km_inicio"]: f for f in document["features"]}
    first, last, outside = by_km[0.0], by_km[0.8], by_km[5.0]
    (w_first,) = first["properties"]["imagenes_comparacion"]["ventanas"]
    (w_last,) = last["properties"]["imagenes_comparacion"]["ventanas"]
    assert w_first["trazo_px"] == windows[0]["trazo_px"]
    assert w_last["trazo_px"] == windows[2]["trazo_px"]
    assert w_first != w_last  # ventanas distintas
    block = outside["properties"]["imagenes_comparacion"]
    assert block["ventanas"] == [] and block["no_disponible"] == NOT_AVAILABLE_TEXT
    # Un indicio `tramo_demasiado_largo` deja todos sus tramos sin ventana.
    long_base = historia_316._write_pair(
        tmp_path / "largo",
        report(record(TOO_LONG_ID, line(X0, Y0, 3000.0), subject_trail_id="VP-SINT-1")),
    )
    long_options = indicio_publication_options(long_base / "publicable", historia_316.CAPAS_315)
    long_manifest = _load(long_base / "comparacion_indicios" / f"{INE}.json")
    assert long_manifest["tramos"][0]["estado"] == "tramo_demasiado_largo"
    _write_synthetic_stretches(
        long_base,
        TOO_LONG_ID,
        (_synthetic_stretch(1, 0.0, 200.0), _synthetic_stretch(2, 800.0, 1000.0)),
    )
    long_site = tmp_path / "site_largo"
    assert (
        historia_316._publicar(
            long_base, long_site, capas=historia_316.CAPAS_315, options=long_options
        )
        == 0
    )
    long_document = _load(long_site / "discrepancias" / f"{INE}.geojson")
    assert len(long_document["features"]) == 2
    for feature in long_document["features"]:
        block = feature["properties"]["imagenes_comparacion"]
        assert block["ventanas"] == [] and block["no_disponible"] == NOT_AVAILABLE_TEXT
    assert "0 con imágenes, 2 sin imágenes" in capsys.readouterr().out


# --- CA12 -----------------------------------------------------------------------------


def test_ca12_rotulo_sin_visto_bueno_no_escribe_nada(
    pipeline: dict[str, Path],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA12. Dado que el rótulo o el aviso de km no tienen el visto bueno del fundador (marca
    `STRETCH_TEXT_VALIDATION` cuya huella no es la de los textos actuales), cuando se publica un
    municipio con algún tramo, entonces sale con 1 y no escribe nada (`… tramos de indicio: el
    rótulo de los tramos no tiene el visto bueno del fundador`), sin repetir el texto."""
    # Hoy la marca es la del comentario del fundador y su huella la de los textos actuales.
    assert compute_stretch_text_hash() == STRETCH_TEXT_VALIDATION.text_hash
    assert STRETCH_TEXT_VALIDATION.validation_url == (
        "https://github.com/murcialito/paso-comun/issues/459#issuecomment-7325074415"
    )
    changed = "km {inicio}–{fin} · {tipo} · TEXTO-CAMBIADO-459"
    monkeypatch.setattr(
        published_stretches,
        "STRETCH_TEXTS",
        {"STRETCH_KM_WARNING": STRETCH_KM_WARNING, "STRETCH_LABEL_TEMPLATE": changed},
    )
    assert compute_stretch_text_hash() != STRETCH_TEXT_VALIDATION.text_hash
    site = tmp_path / "site"
    code, _, err = _publish(pipeline, site, capsys)
    assert code == 1
    assert f"ERROR {INE}: tramos de indicio: {STRETCH_TEXTS_NOT_APPROVED}" in err.splitlines()
    assert STRETCH_TEXTS_NOT_APPROVED == (
        "el rótulo de los tramos no tiene el visto bueno del fundador"
    )
    assert changed not in err and STRETCH_KM_WARNING not in err and "km {inicio}" not in err
    assert _snapshot(site) == {}


# --- CA13 -----------------------------------------------------------------------------


def test_ca13_kit_qfield_y_gpx_admiten_las_claves_sin_exportarlas(
    published: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA13. Dado el fichero nuevo, cuando se ejecutan `publicar-kit-campo` y
    `publicar-kit-campo-qfield`, y el visor exporta un tramo a GPX (`site/gpx.js`), entonces
    admiten `indicio`, `ids_anteriores` y `tramo` (sin exportarlos) y la lista blanca de Python
    (`ALLOWED_PROPERTIES["discrepancias"]`) y la de `gpx.js` siguen siendo iguales; ninguna
    otra clave nueva pasa."""
    entrada = tmp_path / "entrada"
    shutil.copytree(published["site"], entrada)
    salida = tmp_path / "salida"
    common = ["--municipio", INE, "--entrada", str(entrada), "--salida", str(salida)]
    capsys.readouterr()
    assert _run(["publicar-kit-campo", *common]) == 0, capsys.readouterr().err
    assert _run(["publicar-kit-campo-qfield", *common]) == 0, capsys.readouterr().err
    kit = _snapshot(salida / "kit" / INE)
    assert any(name.endswith(".gpx") for name in kit)
    rotulo = _with_axis(published["document"])[0]["properties"]["tramo"]["rotulo"]
    for name, content in kit.items():
        if name.endswith(".zip"):
            continue
        for marker in ("ids_anteriores", rotulo, STRETCH_KM_WARNING, "indicios_por_tramo"):
            assert marker.encode("utf-8") not in content, (name, marker)
    new_keys = {"indicio", "ids_anteriores", "tramo"}
    assert new_keys <= ALLOWED_PROPERTIES["discrepancias"]
    allowed = _node_json(
        tmp_path / "nodo",
        'import { PROPIEDADES_PERMITIDAS } from "./gpx.js";'
        "console.log(JSON.stringify(PROPIEDADES_PERMITIDAS));",
    )
    assert isinstance(allowed, dict)
    assert {layer: set(props) for layer, props in allowed.items()} == {
        layer: set(props) for layer, props in ALLOWED_PROPERTIES.items()
    }
    # Ninguna otra clave nueva pasa: una propiedad fuera de la lista hace fallar el kit.
    bad = copy.deepcopy(published["document"])
    bad["features"][0]["properties"]["km"] = 3
    (entrada / "discrepancias" / f"{INE}.geojson").write_text(json.dumps(bad), encoding="utf-8")
    capsys.readouterr()
    assert _run(["publicar-kit-campo", *common[:-1], str(tmp_path / "salida_mala")]) == 1
    assert_node_tests_pass("H459 CA13", tmp_path / "nodo_tests")


# --- CA14 -----------------------------------------------------------------------------


def test_ca14_orden_de_los_fallos(
    pipeline: dict[str, Path],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA14. Dado un fallo en varias fases a la vez, entonces el orden de los fallos de un
    municipio es: reglas de #94 → informe interno → **tramos** → tabla → imágenes → estado
    jurídico (test que lo fija, con dobles que fallan en orden, lección de #456)."""
    # Capas con el camino actual roto (falla la tabla, no el estado jurídico).
    capas = tmp_path / "capas"
    shutil.copytree(pipeline["derived"], capas)
    (capas / "camino_actual" / f"{INE}.geojson").write_text("{", encoding="utf-8")
    # Estado jurídico curado no válido.
    curated = tmp_path / "curated_vias"
    (curated / INE).mkdir(parents=True)
    (curated / INE / "estado_juridico.json").write_text("{", encoding="utf-8")

    # Imágenes: un doble que falla siempre.
    def failing_images(*args: Any, **kwargs: Any) -> Any:
        raise ComparisonNotPublishableError("motivo-doble-459")

    monkeypatch.setattr(publish_discrepancies, "build_indicio_images", failing_images)
    # #94: un publicable no válido gana a todo.
    not_publishable = tmp_path / "no_publicable"
    shutil.copytree(pipeline["interno"], not_publishable)  # el interno no es la variante publicable
    site = tmp_path / "site"
    everything = {
        "tramos": tmp_path / "sin_tramos",
        "interno": tmp_path / "sin_interno",
        "capas": capas,
        "curated_vias": curated,
    }
    steps: list[tuple[dict[str, Path], str]] = [
        ({**everything, "entrada": not_publishable}, f"ERROR {INE}: no publicable:"),
        (everything, f"ERROR {INE}: {INTERNAL_MISSING}"),
        ({**everything, "interno": pipeline["interno"]}, f"ERROR {INE}: tramos de indicio:"),
        (
            {**everything, "interno": pipeline["interno"], "tramos": pipeline["tramos"]},
            f"ERROR {INE}: tabla de convergencia:",
        ),
        (
            {
                **everything,
                "interno": pipeline["interno"],
                "tramos": pipeline["tramos"],
                "capas": pipeline["derived"],
            },
            "imágenes de comparación: motivo-doble-459",
        ),
    ]
    for changes, expected in steps:
        code, _, err = _publish(pipeline, site, capsys, **changes)
        assert code == 1
        errors = [line_ for line_ in err.splitlines() if line_.startswith("ERROR")]
        assert len(errors) == 1 and expected in errors[0], (expected, err)
        assert _snapshot(site) == {}
    monkeypatch.undo()
    code, _, err = _publish(
        pipeline,
        site,
        capsys,
        interno=pipeline["interno"],
        tramos=pipeline["tramos"],
        curated_vias=curated,
    )
    assert code == 1
    assert f"ERROR {INE}: estado jurídico:" in err, err
    assert _snapshot(site) == {}

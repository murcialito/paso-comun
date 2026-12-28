"""Historia #759 — un tramo que falta en varias fuentes es un solo indicio (ADR 0133).

Datos SINTÉTICOS salvo CA9, que lee los ficheros publicados reales de `site/datos/discrepancias/`
sin regenerarlos. Las marcas de los textos (unión y revisión pública) se ponen con `monkeypatch`:
la de la unión la da el fundador en la PR."""

import argparse
import dataclasses
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.published_layers.discrepancy_sink import (
    UNION_COUNT_KEYS,
    UNION_SIDECAR_KEYS,
    GeoJsonPublishedDiscrepancySink,
)
from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.cli import main as cli
from parcel_intel.domain import indicio_public_review_texts as review_texts
from parcel_intel.domain import indicio_union_texts as union_texts
from parcel_intel.domain.discrepancy_report import DiscrepancyRecord
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.indicio_package import (
    build_indicio_index,
    build_indicio_package,
    indicio_fingerprint,
    indicio_package_problems,
    reviewable_indicios,
)
from parcel_intel.domain.indicio_public_review import public_review_mark
from parcel_intel.domain.indicio_review import (
    IndicioReview,
    IndicioReviewSet,
    reconcile_indicios,
)
from parcel_intel.domain.indicio_union import merge_contrast_sources
from parcel_intel.domain.kit_campo import (
    PublishedFeature,
    PublishedLayerFile,
    build_kit_layer,
)
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.published_discrepancy import DiscrepancyLayerPublication
from parcel_intel.domain.trail import SourceKind
from tests.application.test_publish_discrepancies import _pair, _Reviews, _Setup
from tests.fixtures.backoffice_indicios.generar import ID_D, INDICIO_D, write_published
from tests.fixtures.indicios_revision import published_file, reviewables
from tests.infra.nodo_revision import WORKER, assert_node_tests_pass, run_node_script
from tests.site.nodo import assert_node_tests_pass as assert_site_node_tests_pass
from tests.union_support import (
    ABSORBED_INDICIO,
    ABSORBED_ORIGIN_SHA,
    ABSORBED_TRAMO,
    INE,
    KEPT_ORIGIN_SHA,
    OTHER_LINE,
    approve_union_texts,
    fingerprints,
    on_axis,
    publication,
    record,
    united_document,
)

pytestmark = pytest.mark.acceptance


@pytest.fixture(autouse=True)
def _sin_guarda_de_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    """Los importadores se niegan con `CI` o `GITHUB_ACTIONS` definidas (solo el fundador los lanza
    en local); el CI de GitHub las define, así que se quitan en estos tests (como #566)."""
    for name in cli.PRIVATE_DATA_ENV_GUARD:
        monkeypatch.delenv(name, raising=False)


ROOT = Path(__file__).resolve().parents[2]
REAL = ROOT / "site" / "datos" / "discrepancias"
REPO = "https://example.invalid/repo"
CATASTRO = "trazado derivado de datos del Catastro"
IGN = "red de transporte del IGN"
AT = datetime(2026, 12, 10, 9, tzinfo=UTC)


@pytest.fixture
def marked(monkeypatch: pytest.MonkeyPatch) -> TextValidation:
    """Marca de los textos de la unión y de la revisión pública (solo en el test)."""
    monkeypatch.setattr(
        review_texts,
        "INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION",
        TextValidation(
            datetime(2026, 12, 9).date(),
            "https://example.invalid/sintetico",
            review_texts.compute_indicio_public_review_text_hash(),
        ),
    )
    return approve_union_texts(monkeypatch)


def _records(
    kind: str = "AUSENTE_EN_FUENTE", *extra: DiscrepancyRecord
) -> tuple[DiscrepancyRecord, ...]:
    pair = (record("ign_red_transporte", kind=kind), record("catastro_vt", kind=kind))  # type: ignore[arg-type]
    return (*pair, *extra)


def _publish(
    tmp_path: Path, records: tuple[DiscrepancyRecord, ...], reviews: Any = None
) -> tuple[Any, DiscrepancyLayerPublication, dict[str, Any], dict[str, Any], str]:
    """Publica con el caso de uso (dobles de #94/#316) y el sink real en `tmp_path`."""
    setup = _Setup([_pair(INE, *records)], reviews=reviews)
    result = setup.use_case.execute([INE])
    assert result.failures == (), result.failures
    (published,) = setup.sink.calls[0]
    GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish([published])
    path = tmp_path / "discrepancias" / f"{INE}.geojson"
    text = path.read_text(encoding="utf-8")
    sidecar = json.loads(
        (tmp_path / "discrepancias" / f"{INE}.geojson.procedencia.json").read_text("utf-8")
    )
    return result, published, json.loads(text), sidecar, text


def _origin_pairs() -> tuple[dict[SourceKind, str], dict[SourceKind, str]]:
    """Ids de tramo y de indicio de cada origen, tal como se publicarían sin unir."""
    pub = publication(*_records())
    tramos = {i.counterpart_kind: i.public_id for i in pub.content.items}
    indicios = {i.counterpart_kind: i.indicio_id for i in pub.content.items}
    return tramos, indicios  # type: ignore[return-value]


# --- CA1 -----------------------------------------------------------------------------------


def test_ca1_una_feature_con_las_dos_fuentes_de_contraste(tmp_path: Path, marked: Any) -> None:
    """CA1. Dado dos indicios de un municipio con el mismo tipo, el mismo criterio y la misma
    geometría de tramo (misma vía y mismos km) que solo difieren en la fuente de contraste,
    cuando se publica `discrepancias`, entonces sale **una** feature con el campo de fuentes de
    contraste que lista ambas, y ninguna otra feature con esa geometría y tipo."""
    _, _, document, _, _ = _publish(tmp_path, _records())
    (feature,) = document["features"]
    assert feature["properties"]["union"]["fuentes"] == [CATASTRO, IGN]
    same = [
        f
        for f in document["features"]
        if f["geometry"] == feature["geometry"]
        and f["properties"]["tipo"] == feature["properties"]["tipo"]
    ]
    assert same == [feature]
    # Con eje (misma vía y mismos km), igual.
    merged = merge_contrast_sources(
        on_axis(publication(*_records())), fingerprints(on_axis(publication(*_records())))
    )
    (item,) = merged.publication.content.items
    assert item.union is not None and item.union.sources == (CATASTRO, IGN)


# --- CA2 -----------------------------------------------------------------------------------


def test_ca2_un_tramo_de_una_sola_fuente_no_cambia_ni_un_byte(tmp_path: Path, marked: Any) -> None:
    """CA2. Dado un tramo que falta en una sola fuente, cuando se publica, entonces la feature
    es idéntica byte a byte a la de hoy (mismo id, mismos ids anteriores, misma huella). Los
    municipios sin pares (28043, 28180) no cambian en nada."""
    single = record("ign_red_transporte", zone=OTHER_LINE)
    _, alone, alone_doc, alone_side, _ = _publish(tmp_path / "solo", (single,))
    assert "union_fuentes_contraste" not in alone_side
    # Sin grupos, la unión devuelve el mismo objeto: ni un byte distinto.
    assert merge_contrast_sources(alone, fingerprints(alone)).publication is alone
    _, _, mixed_doc, _, _ = _publish(tmp_path / "mezcla", _records("AUSENTE_EN_FUENTE", single))
    (before,) = alone_doc["features"]
    (after,) = [f for f in mixed_doc["features"] if f["id"] == before["id"]]
    assert json.dumps(after, sort_keys=True) == json.dumps(before, sort_keys=True)
    # Misma huella `huella_indicio@1` del tramo de una sola fuente con y sin el par al lado.
    assert _fingerprint_of(tmp_path / "solo", before["id"]) == _fingerprint_of(
        tmp_path / "mezcla", before["id"]
    )
    # Municipios reales sin pares: ningún grupo que unir en lo publicado.
    for code in ("28043", "28180"):
        groups = _real_groups(code)
        assert groups["pares"] == [], code


def _fingerprint_of(root: Path, tramo_id: str) -> str:
    (item,) = (i for i in reviewable_indicios(published_file_from(root)) if i.tramo_id == tramo_id)
    return indicio_fingerprint(item)


# --- CA3 -----------------------------------------------------------------------------------


def test_ca3_la_ficha_dice_en_que_fuentes_no_aparece(tmp_path: Path, marked: Any) -> None:
    """CA3. Dada la feature unida, cuando se lee la ficha, entonces el texto dice en qué fuentes
    no aparece («no aparece en el Catastro ni en la red de transporte del IGN», redacción final
    con la marca del fundador) y la evidencia y la tabla de convergencia llevan las filas de las
    dos fuentes."""
    _, _, document, _, _ = _publish(tmp_path, _records())
    (feature,) = document["features"]
    props = feature["properties"]
    assert props["texto"] == (
        "Indicio a verificar: según vías pecuarias (IDEM) (2014), existe un trazado en este tramo "
        f"que no aparece ni en {CATASTRO} (2025) ni en {IGN} (2026)."
    )
    assert [(e["papel"], e["fuente"]) for e in props["evidencia"]] == [
        ("sujeto", "vías pecuarias (IDEM)"),
        ("contraparte", CATASTRO),
        ("contraparte", IGN),
    ]
    sources = {row["fuente"] for row in props["convergencia"]["filas"]}
    assert {"catastro_vt", "ign_red_transporte"} <= sources
    # El visor la pinta sin cambios (evidencia de cualquier longitud): test de Node «H759 CA3».
    assert_site_node_tests_pass("H759 CA3", tmp_path / "node")


# --- CA4 -----------------------------------------------------------------------------------


def test_ca4_ids_anteriores_de_cada_origen_y_enlace_antiguo(tmp_path: Path, marked: Any) -> None:
    """CA4. Dada la feature unida, cuando se leen sus `ids_anteriores`, entonces contienen el id
    público de tramo y el id del indicio de **cada** uno de los dos tramos de origen, y un enlace
    antiguo `?tramo=<id viejo>` resuelve a la feature unida."""
    pub = on_axis(publication(*_records()))
    tramos = {i.counterpart_kind: i for i in pub.content.items}
    (merged,) = merge_contrast_sources(pub, fingerprints(pub)).publication.content.items
    for origin in tramos.values():
        assert origin.indicio_id in (merged.public_id, *merged.previous_ids)
        assert origin.public_id in (merged.public_id, *merged.previous_ids)
    assert merged.public_id == tramos["catastro_vt"].public_id
    # Precisión: si el indicio absorbido conserva otro tramo, su id de indicio no pasa (lo fija
    # `tests/domain/test_indicio_union.py`). El visor resuelve el enlace: «H759 CA4».
    assert_site_node_tests_pass("H759 CA4", tmp_path / "node", minimum=1)


# --- CA5 -----------------------------------------------------------------------------------


def test_ca5_un_rechazo_en_r2_vale_para_el_tramo_unido(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Dado un rechazo ya tomado en R2 sobre cualquiera de los dos tramos de origen (caso
    28170), cuando se exporta e importa, entonces la decisión vale para el tramo unido y no queda
    huérfana ni se pierde. La regla de traslado (qué huella acepta, qué pasa si los dos origenes
    tienen decisiones contrarias) la fija el ADR. Una **aprobación** nunca se traslada sin que
    alguien vea el tramo unido: caduca como hoy (ADR 0107 §7)."""
    for tramo, sha in ((ABSORBED_TRAMO, ABSORBED_ORIGIN_SHA), (ID_D, KEPT_ORIGIN_SHA)):
        for decision, status in (("rechazado", "rejected"), ("aprobado", "proposed")):
            case = tmp_path / f"{tramo}-{decision}"
            export = _worker_export(tramo, sha, decision)
            code = _import(case, export, "informar")
            assert code == 0
            state = _state(case)
            (united,) = (i for i in state.indicios if i.tramo_id == ID_D)
            assert united.status == status, (tramo, decision)
            if decision == "rechazado":
                assert state.orphans == ()
            else:
                assert not (case / "curated" / INE / "revisiones").exists()


# --- CA6 -----------------------------------------------------------------------------------


def test_ca6_la_confianza_es_la_mayor_nunca_la_suma(marked: Any) -> None:
    """CA6. Dado un tramo unido, cuando se calcula la confianza, entonces la regla está
    documentada y fijada por test (propuesta: la mayor de las dos, nunca la suma; la
    convergencia del ADR 0057 lista las filas de ambas fuentes)."""
    for low, high, expected in ((0.3, 0.55, "alta"), (0.3, 0.35, "media"), (0.1, 0.2, "baja")):
        pub = publication(
            record("catastro_vt", confidence=low), record("ign_red_transporte", confidence=high)
        )
        (merged,) = merge_contrast_sources(pub, fingerprints(pub)).publication.content.items
        assert merged.card.confidence_level == expected
        keys = {r.source_key for r in merged.convergence.rows}
        assert {"catastro_vt", "ign_red_transporte"} <= keys
    adr = (ROOT / "docs" / "adr" / "0133-union-de-tramos-por-fuente-de-contraste.md").read_text(
        "utf-8"
    )
    assert "la mayor de los orígenes, nunca la suma" in adr


# --- CA7 -----------------------------------------------------------------------------------


def test_ca7_determinista_y_sin_depender_del_orden(tmp_path: Path, marked: Any) -> None:
    """CA7. El orden de la cola, el id público de tramo y la huella del tramo unido son
    deterministas y reproducibles byte a byte; el id del tramo unido no depende del orden en que
    se procesan las fuentes."""
    one = _publish(tmp_path / "a", _records())[4]
    two = _publish(tmp_path / "b", _records())[4]
    assert one == two
    reverse = _publish(tmp_path / "c", tuple(reversed(_records())))[2]
    assert json.dumps(reverse["features"]) == json.dumps(json.loads(one)["features"])
    items = reviewable_indicios(published_file_from(tmp_path / "a"))
    again = reviewable_indicios(published_file_from(tmp_path / "c"))
    assert [indicio_fingerprint(i) for i in items] == [indicio_fingerprint(i) for i in again]


def published_file_from(root: Path) -> Any:
    from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader

    return PublishedIndicioFileReader(root).read(INE)


# --- CA8 -----------------------------------------------------------------------------------


def test_ca8_la_procedencia_lleva_la_regla_y_el_recuento(tmp_path: Path, marked: Any) -> None:
    """CA8. Dado el `.procedencia.json`, cuando se publica, entonces lleva la regla de unión y el
    recuento de tramos unidos por municipio (sin ids)."""
    _, _, document, sidecar, _ = _publish(tmp_path, _records())
    block = sidecar["union_fuentes_contraste"]
    assert set(block) == set(UNION_SIDECAR_KEYS)
    assert block["metodo"] == "union_contraste@1"
    assert block["regla"] == union_texts.UNION_RULE_TEXT
    assert block["textos"]["huella"] == union_texts.compute_union_text_hash()
    assert set(block["recuento"]) == set(UNION_COUNT_KEYS)
    assert block["recuento"] == {"tramos_unidos": 1, "tramos_absorbidos": 1, "pares_no_unidos": 0}
    text = json.dumps(block)
    tramos, indicios = _origin_pairs()
    for value in (*tramos.values(), *indicios.values(), document["features"][0]["id"]):
        assert value not in text


# --- CA9 -----------------------------------------------------------------------------------


def _real_groups(code: str) -> dict[str, Any]:
    """Pares de lo publicado real con la misma clave de unión (tipo, criterio, geometría, tramo y
    sujeto) y si se unirían (misma tabla salvo ortofoto, mismo estado jurídico, planeamiento y
    textos fijos; nunca `DESPLAZAMIENTO`)."""
    document = json.loads((REAL / f"{code}.geojson").read_text("utf-8"))
    groups: dict[str, list[dict[str, Any]]] = {}
    for feature in document["features"]:
        props = feature["properties"]
        if len(props.get("evidencia", [])) != 2:
            continue
        key = json.dumps(
            [props["tipo"], props["criterio"], feature["geometry"], props["tramo"]]
            + [props["evidencia"][0]],
            sort_keys=True,
        )
        groups.setdefault(key, []).append(feature)

    def signature(feature: dict[str, Any]) -> str:
        props = feature["properties"]
        table = props["convergencia"]
        rows = [
            (r["fuente"], r["valor"], r.get("anio"))
            for r in table["filas"]
            if not r["fuente"].startswith("ortofoto:")
        ]
        return json.dumps(
            [props.get(k) for k in ("estado_juridico", "planeamiento", "etiqueta", "aviso")]
            + [props["descripcion_criterio"], table["titulo"], table["aviso"]]
            + [table["metodo"], table["criterio"], rows],
            sort_keys=True,
        )

    pairs = [g for g in groups.values() if len(g) > 1]
    near = [
        f
        for f in document["features"]
        if f["properties"].get("union", {}).get("metodo") == "union_casi_igual@1"
    ]
    mergeable = [
        g
        for g in pairs
        if g[0]["properties"]["tipo"] != "DESPLAZAMIENTO" and len({signature(f) for f in g}) == 1
    ]
    return {
        "features": len(document["features"]),
        "united": sum(1 for f in document["features"] if "union" in f["properties"]),
        # Tramos que absorbe la unión por casi igualdad de #804 (ADR 0140), que esta CA no mide.
        "near_united": len(near),
        "near_absorbed": sum(len(f["properties"]["union"]["origenes"]) - 1 for f in near),
        "pares": pairs,
        "unibles": mergeable,
    }


@pytest.mark.integration
def test_ca9_la_publicacion_real_pierde_los_pares_duplicados() -> None:
    """CA9. [integración] Dada la publicación real de 28013, 28052 y 28170, cuando se vuelve a
    publicar, entonces desaparecen los 8, 3 y 1 pares duplicados (de 75, 85 y 4 indicios a 67, 82
    y 3 elementos en esos tres, salvo diferencias que explique el ADR) y 28043 y 28180 salen sin
    cambios.

    No bloquea: si `site/datos` aún no se ha vuelto a publicar, comprueba sobre lo publicado hoy
    que la regla de unión da 68, 82 y 3 elementos (un par `SOLAPE` de 28013 no se une, ADR 0133);
    si ya se volvió a publicar con la marca, comprueba esos recuentos en el fichero."""
    # Tras #792 (astillas del límite municipal, regeneración del 2026-12-13) salen 10 indicios
    # de 28013 y 19 de 28052, y con ellos 4 pares de 28013 y 1 de 28052: la publicación real
    # queda en 58 y 63 elementos. Los recuentos de #759 sin #792 eran (8, 7, 68) y (3, 3, 82).
    # Tras #793 (regeneración del 2026-12-13) salen 3 indicios más de 28013, todos sus tramos
    # fuera del municipio, y con ellos un par: 28013 queda en 55 elementos.
    # Tras la regeneración @4 (PR #924, criterio discrepancia_trazados v5) cambian los indicios de
    # fondo: 28013 sale con 60 elementos, 28052 con 4 pares exactos unidos y 64, y 28170 con 5. En
    # 28170 un tramo unido se retira después por un rechazo vigente (revisión trasladada, #847):
    # el recuento de la unión lo cuenta y la capa no lo publica.
    # Tras #930 (ADR 0163, republicación #933) la unión casi igual de 28170 publica además su
    # resto como tramo propio: 28170 queda en 6 (los 5 de antes y el resto).
    # Tras #1007 (retirada_trozos@4) 28013 pierde un tramo publicado de menos de 10 m: 59.
    # Tras la regeneración del piloto con @5 (#1033, #1039, #1074; PR #1088) cambian otra vez los
    # indicios de fondo: 28013 queda en 57 elementos con 2 pares exactos unidos, 28052 en 65 con 2
    # y 28170 en 5 con 1.
    expected = {"28013": (3, 2, 57), "28052": (2, 2, 65), "28170": (1, 1, 5)}
    for code, (pairs, mergeable, after) in expected.items():
        groups = _real_groups(code)
        if groups["united"]:
            assert groups["features"] + groups["near_absorbed"] == after, code
            sidecar = json.loads((REAL / f"{code}.geojson.procedencia.json").read_text("utf-8"))
            count = sidecar["union_fuentes_contraste"]["recuento"]
            near = count.get("tramos_unidos_casi_iguales", 0)
            assert count["tramos_unidos"] - near == mergeable, code
            assert count["pares_no_unidos"] == pairs - mergeable, code
            continue
        assert len(groups["pares"]) == pairs, code
        assert len(groups["unibles"]) == mergeable, code
        absorbed = sum(len(g) - 1 for g in groups["unibles"])
        assert groups["features"] - absorbed == after, code
    for code in ("28043", "28180"):
        groups = _real_groups(code)
        assert groups["pares"] == [] and groups["united"] == groups["near_united"], code


# --- CA10 ----------------------------------------------------------------------------------


def test_ca10_sin_la_marca_no_se_publican_tramos_unidos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA10. Los textos públicos nuevos (la línea de fuentes de la ficha y el rótulo si cambia)
    llevan marca del fundador con huella (patrón `TextValidation`); sin ella no se publican tramos
    unidos."""
    assert union_texts.union_texts_approved()  # la marca vigente casa con su huella
    monkeypatch.setattr(union_texts, "UNION_TEXT_VALIDATION", None)
    result, published, document, sidecar, _ = _publish(tmp_path, _records())
    assert len(document["features"]) == 2
    assert all("union" not in f["properties"] for f in document["features"])
    assert "union_fuentes_contraste" not in sidecar
    assert result.union_warning == union_texts.UNION_TEXTS_NOT_APPROVED
    # La última barrera del sink tampoco deja salir un AUSENTE_EN_FUENTE unido sin la marca.
    pub = publication(*_records())
    with pytest.MonkeyPatch.context() as patch:
        approve_union_texts(patch)
        merged = merge_contrast_sources(pub, fingerprints(pub)).publication
    with pytest.raises(PublishedLayerError, match="textos sin aprobar"):
        GeoJsonPublishedDiscrepancySink(tmp_path / "x", REPO).render(merged)
    # La CLI imprime el aviso con la huella que hay que aprobar.
    line = cli.union_warning_line(result.union_warning)
    assert union_texts.compute_union_text_hash() in line and line.startswith("AVISO ")


# --- CA11 ----------------------------------------------------------------------------------


def _worker_export(tramo: str, sha: str, decision: str) -> dict[str, Any]:
    """`exportacion_indicios@1` real del Worker: decisión sobre un origen antes de unir y
    exportación con el índice unido (escenario `escenarios-exportacion-union.mjs`)."""
    united = next(i for i in reviewables(united_document()) if i.tramo_id == ID_D)
    argument = {
        "ine": "28043",
        "unido": {"id": ID_D, "sha": indicio_fingerprint(united)},
        "origenes": [
            {"id": ID_D, "sha": KEPT_ORIGIN_SHA},
            {"id": ABSORBED_TRAMO, "sha": ABSORBED_ORIGIN_SHA},
        ],
        "decisiones": [[tramo, sha, decision, "revisora-a"]],
    }
    result: dict[str, Any] = json.loads(
        run_node_script(WORKER / "test" / "escenarios-exportacion-union.mjs", json.dumps(argument))
    )
    return result


def _import(case: Path, export: dict[str, Any], policy: str) -> int:
    write_published(case / "pub", united_document())
    (case / "revisoras.json").write_text(
        json.dumps({"revisoras": [], "vigente_desde": "2026-12-01"}), encoding="utf-8"
    )
    entry = case / "e.json"
    entry.write_text(json.dumps(export), encoding="utf-8")
    argv = [
        "importar-decisiones-indicios",
        "--municipio",
        "28043",
        "--entrada",
        str(entry),
        "--curated",
        str(case / "curated"),
        "--publicado",
        str(case / "pub"),
        "--revisoras",
        str(case / "revisoras.json"),
        "--caducadas",
        policy,
    ]
    args: argparse.Namespace = cli._build_parser().parse_args(argv)
    return int(args.func(args))


def _state(case: Path) -> Any:
    from parcel_intel.adapters.curated_indicios.files import CuratedIndicioReviewFiles

    reviews = CuratedIndicioReviewFiles(case / "curated", case / "revisoras.json").reviews("28043")
    return reconcile_indicios("28043", reviewables(united_document()), reviews)


def test_ca11_el_worker_exporta_y_la_importacion_guarda_el_origen(tmp_path: Path) -> None:
    """CA11. Dado un rechazo en R2 sobre un tramo de origen (también el que conserva el id) con
    la huella que ese tramo tenía antes de unir, cuando el backoffice ya está armado con el
    paquete unido, entonces `GET /api/indicios/exportar` lo exporta con su `tramo_id` y su huella
    de origen (no cuenta como `fuera_del_indice` ni `huella_caducada`) y
    `importar-decisiones-indicios`, también con `--caducadas informar`, lo escribe en
    `curated/indicios/<ine>/revisiones/<alias>.json` con el `tramo` y el `indicio` de origen. Una
    aprobación en el mismo caso sigue fuera (`fuera_del_indice`/`huella_caducada` en el Worker;
    caducada o ausente en la importación)."""
    assert_node_tests_pass("^H759 CA11:", 5)
    for tramo, sha, indicio in (
        (ABSORBED_TRAMO, ABSORBED_ORIGIN_SHA, ABSORBED_INDICIO),
        (ID_D, KEPT_ORIGIN_SHA, INDICIO_D),
    ):
        export = _worker_export(tramo, sha, "rechazado")
        assert [(d["tramo_id"], d["tramo_sha256"]) for d in export["decisiones"]] == [(tramo, sha)]
        assert export["resumen"]["no_exportados"]["fuera_del_indice"] == 0
        assert export["resumen"]["no_exportados"]["huella_caducada"] == 0
        for policy in ("fallar", "informar"):
            case = tmp_path / f"{tramo}-{policy}"
            assert _import(case, export, policy) == 0
            written = json.loads(
                (case / "curated" / "28043" / "revisiones" / "revisora-a.json").read_text("utf-8")
            )
            (entry,) = written["revisiones"]
            assert (entry["tramo"], entry["indicio"], entry["huella_sha256"]) == (
                tramo,
                indicio,
                sha,
            )
        approval = _worker_export(tramo, sha, "aprobado")
        assert approval["decisiones"] == []
        motive = "fuera_del_indice" if tramo == ABSORBED_TRAMO else "huella_caducada"
        assert approval["resumen"]["no_exportados"][motive] == 1


# --- CA12 ----------------------------------------------------------------------------------


def test_ca12_decisiones_contrarias_en_los_origenes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA12. Dadas decisiones contrarias en los orígenes (un rechazo en uno y, en otro, una
    aprobación con su huella de origen), cuando se reconcilia, entonces el tramo unido resuelve
    con la tabla común (los rechazos cuentan, la aprobación no), la aprobación sale huérfana
    `id_anterior`, `revision-indicios` sale con 1 y la feature unida **no** lleva marca pública
    `revision`."""
    assert_node_tests_pass("^H759 CA12:", 1)
    rejection = IndicioReview(
        ID_D, INDICIO_D, "rejected", "revisora-a", AT, KEPT_ORIGIN_SHA, "Visto en el terreno."
    )
    approval = IndicioReview(
        ABSORBED_TRAMO, ABSORBED_INDICIO, "approved", "revisora-b", AT, ABSORBED_ORIGIN_SHA
    )
    state = reconcile_indicios(
        "28043", reviewables(united_document()), IndicioReviewSet((rejection, approval))
    )
    (united,) = (i for i in state.indicios if i.tramo_id == ID_D)
    assert united.status == "rejected" and united.origin_conflict
    (orphan,) = state.orphans
    assert orphan.review == approval and orphan.reason == "id_anterior"
    assert public_review_mark(united) is None
    # `revision-indicios` sale con 1 y avisa del conflicto.
    write_published(tmp_path / "pub", united_document())
    from tests.fixtures.indicios_revision import review_entry, write_reviews

    write_reviews(
        tmp_path / "curated",
        "revisora-a",
        [
            review_entry(
                ID_D, INDICIO_D, "revisora-a", "rechazado", sha=KEPT_ORIGIN_SHA, note="Visto."
            )
        ],
    )
    write_reviews(
        tmp_path / "curated",
        "revisora-b",
        [review_entry(ABSORBED_TRAMO, ABSORBED_INDICIO, "revisora-b", sha=ABSORBED_ORIGIN_SHA)],
    )
    (tmp_path / "revisoras.json").write_text(
        json.dumps({"revisoras": [], "vigente_desde": "2026-12-01"}), encoding="utf-8"
    )
    args = cli._build_parser().parse_args(
        [
            "revision-indicios",
            "--municipio",
            "28043",
            "--publicado",
            str(tmp_path / "pub"),
            "--curated",
            str(tmp_path / "curated"),
            "--revisoras",
            str(tmp_path / "revisoras.json"),
        ]
    )
    capsys.readouterr()
    assert int(args.func(args)) == 1
    out = capsys.readouterr().out
    assert f"huérfana {ABSORBED_TRAMO} revisora-b motivo=id_anterior" in out
    assert "otro tramo de origen tiene una aprobación" in out


# --- CA13 ----------------------------------------------------------------------------------


def test_ca13_rechazo_heredado_da_sin_confirmar(tmp_path: Path, marked: Any) -> None:
    """CA13. Dado un tramo unido con un rechazo heredado con su huella de origen y sin conflicto,
    cuando se publica, entonces lleva `revision.estado = "sin_confirmar"` (ADR 0129 §3 enmendado);
    con un rechazo de una huella de origen distinta, sin marca.

    Enmendado por #871 (ADR 0153 §1): con la huella de origen, el tramo unido se retira."""
    _, _, document, _, _ = _publish(tmp_path / "base", _records())
    (feature,) = document["features"]
    absorbed = feature["properties"]["union"]["origenes"][1]
    for sha, retired in ((absorbed["huella_sha256"], True), ("f" * 64, False)):
        review = IndicioReview(
            absorbed["tramo"], absorbed["indicio"], "rejected", "revisora-a", AT, sha, "Visto."
        )
        _, _, marked_doc, _, _ = _publish(
            tmp_path / sha[:4], _records(), reviews=_Reviews(IndicioReviewSet((review,)))
        )
        if retired:
            assert marked_doc["features"] == []
        else:
            (out,) = marked_doc["features"]
            assert "revision" not in out["properties"]


# --- CA14 ----------------------------------------------------------------------------------


def test_ca14_imagenes_si_tabla_no(tmp_path: Path, marked: Any) -> None:
    """CA14. Dados dos tramos con la misma clave de unión: si solo difieren en las imágenes (uno
    con ventana y otro «Imagen no disponible») y en las filas `ortofoto:*` de la convergencia,
    entonces se unen con la ventana y las filas del primer origen que tiene ventana. Si difieren
    en el valor o los años de una fila de capa (`via_pecuaria_oficial`, `ign_red_transporte`,
    `catastro_vt`, históricas), en el estado jurídico, la cita del callejero, el planeamiento o el
    rótulo, entonces **no** se unen, salen como hoy y se cuentan en `pares_no_unidos` del
    `.procedencia.json`."""
    import copy

    from parcel_intel.domain.publication import PublishableLayer
    from parcel_intel.domain.published_comparison import NOT_AVAILABLE_TEXT
    from parcel_intel.domain.published_discrepancy import PublishedDiscrepancy

    pub = publication(*_records())
    items = list(pub.content.items)
    catastro = next(i for i in items if i.counterpart_kind == "catastro_vt")
    ign = next(i for i in items if i.counterpart_kind == "ign_red_transporte")
    blind = dataclasses.replace(
        catastro,
        images=dataclasses.replace(catastro.images, window=None, not_available=NOT_AVAILABLE_TEXT),
    )

    def with_items(new: list[PublishedDiscrepancy]) -> DiscrepancyLayerPublication:
        return dataclasses.replace(
            pub,
            content=PublishableLayer[PublishedDiscrepancy](name=pub.content.name, items=tuple(new)),
        )

    merged = merge_contrast_sources(with_items([blind, ign]), fingerprints(pub)).publication
    (item,) = merged.content.items
    assert item.images == ign.images and item.public_id == catastro.public_id
    ortho = [r for r in item.convergence.rows if r.source_key.startswith("ortofoto:")]
    assert ortho == [r for r in ign.convergence.rows if r.source_key.startswith("ortofoto:")]
    # Una fila de capa con otro valor: no se unen y se cuentan.
    rows = []
    for row in catastro.convergence.rows:
        if row.source_key == "via_pecuaria_oficial":
            row = copy.copy(row)
            object.__setattr__(row, "value", "no_aparece" if row.value == "aparece" else "aparece")
        rows.append(row)
    odd = dataclasses.replace(
        catastro, convergence=dataclasses.replace(catastro.convergence, rows=tuple(rows))
    )
    kept = merge_contrast_sources(with_items([odd, ign]), fingerprints(pub)).publication
    assert len(kept.content.items) == 2
    assert kept.union_notes is not None and kept.union_notes.not_merged == 1
    for change in (
        {"legal_status": ign.legal_status + ign.legal_status or ("x",)},
        {"card": dataclasses.replace(catastro.card, label="otro rótulo")},
    ):
        other = dataclasses.replace(catastro, **change)
        result = merge_contrast_sources(with_items([other, ign]), fingerprints(pub)).publication
        assert len(result.content.items) == 2
        assert result.union_notes is not None and result.union_notes.not_merged == 1


# --- CA15 ----------------------------------------------------------------------------------


def test_ca15_union_fuera_del_kit_de_la_huella_y_del_paquete(tmp_path: Path) -> None:
    """CA15. La propiedad `union` no sale en el kit de campo, QField ni el GPX (se admite y se
    descarta), no entra en la huella `huella_indicio@1` ni en las `propiedades` del
    `paquete_indicio@1`; el `indice_paquetes_indicios@1` lleva `origenes` solo en las entradas
    unidas y la barrera lo admite."""
    document = united_document()
    features = document["features"]
    assert isinstance(features, list)
    file = published_file(document)
    (united,) = (f for f in file.features if f.identifier == ID_D)
    layer = build_kit_layer(
        PublishedLayerFile(
            layer="discrepancias",
            municipality_code="28043",
            features=(
                PublishedFeature(
                    ID_D,
                    MultiLineGeometry(lines=(((-3.4, 40.08), (-3.39, 40.09)),), srid=4326),  # type: ignore[arg-type]
                    united.properties,
                ),
            ),
            source="s",
            license="CC BY 4.0",
            attribution=("a",),
            notice="aviso",
        )
    )
    (tramo,) = layer.tramos
    for value in (ABSORBED_TRAMO, ABSORBED_INDICIO, ABSORBED_ORIGIN_SHA, "union_contraste"):
        assert value not in tramo.description and value not in tramo.name
    items = reviewable_indicios(file)
    plain = {i.tramo_id: indicio_fingerprint(i) for i in reviewables()}
    assert {i.tramo_id: indicio_fingerprint(i) for i in items} == plain
    item = next(i for i in items if i.tramo_id == ID_D)
    block = {"estado": "sin_datos", "motivo": "capa sin publicar"}
    package = build_indicio_package(file, item, {"vias_pecuarias": block, "camino_actual": block})
    assert "union" not in package["propiedades"]  # type: ignore[operator]
    assert indicio_package_problems(package, "paquete") == ()
    index = build_indicio_index(file, items)
    entries = index["indicios"]
    assert isinstance(entries, list)
    assert [("origenes" in e) for e in entries] == [i.tramo_id == ID_D for i in items]
    assert indicio_package_problems(index, "indice") == ()
    # GPX: test de Node «H759 CA15» del visor; el Worker solo lee `origenes` en indicios.
    assert_site_node_tests_pass("H759 CA15", tmp_path / "node")
    assert_node_tests_pass("^H759 CA15:", 1)


# --- CA16 ----------------------------------------------------------------------------------


def test_ca16_solape_sin_eje_y_desplazamiento(tmp_path: Path, marked: Any) -> None:
    """CA16. Dados dos indicios `SOLAPE` del mismo tramo, uno contra el Catastro y otro contra el
    IGN, cuando se publica, entonces sale una feature con las dos contrapartes en `evidencia` y en
    `union.fuentes`, y con el texto de unión de `SOLAPE` (desde #819, con su propia plantilla
    y la marca de esa historia). Dados dos indicios **sin eje** de la misma clave, cuando se
    publica, entonces se unen igual: el id es el del indicio del primer origen y el otro id
    de indicio pasa a `ids_anteriores`. Dados dos `DESPLAZAMIENTO` de la misma clave, no se unen
    y se cuentan en `pares_no_unidos`. Hoy no hay ninguno, ni tampoco ningún par sin eje."""
    tramos, indicios = _origin_pairs()
    _, _, document, _, _ = _publish(tmp_path / "solape", _records("SOLAPE"))
    (feature,) = document["features"]
    props = feature["properties"]
    assert props["union"]["fuentes"] == [CATASTRO, IGN]
    assert [e["fuente"] for e in props["evidencia"][1:]] == [CATASTRO, IGN]
    assert props["texto"].startswith("Indicio a verificar: ")
    assert "muestran el trazado de vías pecuarias (IDEM) en otra parte de la vía" in props["texto"]
    assert "coincide en parte" not in props["texto"]
    # Sin eje (AUSENTE_EN_FUENTE): id del indicio del Catastro; el del IGN, en ids_anteriores.
    _, _, document, _, _ = _publish(tmp_path / "sin_eje", _records())
    (feature,) = document["features"]
    assert feature["id"] == indicios["catastro_vt"]
    assert feature["properties"]["tramo"]["estado"] == "sin_eje"
    assert indicios["ign_red_transporte"] in feature["properties"]["ids_anteriores"]
    _, _, document, sidecar, _ = _publish(tmp_path / "desp", _records("DESPLAZAMIENTO"))
    assert len(document["features"]) == 2
    assert sidecar["union_fuentes_contraste"]["recuento"]["pares_no_unidos"] == 1

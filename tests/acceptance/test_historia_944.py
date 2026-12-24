"""Historia #944 — exportar e importar decisiones con traslados sin duplicar ni perder segundas
revisiones (hija C de #941, ADR 0164).

Los criterios del Worker los cubren los tests de Node de
`infra/revision-worker/test/exportar-traslados.test.mjs` (`H944 CA<k>: …`), con dobles de ASSETS y
de R2; los de la importación, los casos de uso con lectores en memoria. Ninguno toca la red salvo el
CA7, que corre en local con los datos reales (`data/derived/backoffice/`).
"""

# ruff: noqa: E501  (las docstrings copian el criterio literal)

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.domain import backoffice_transfers as domain
from parcel_intel.domain.candidate_review import (
    _resolve_all,  # noqa: PLC2701
    transferred_candidate_reviews,
)
from parcel_intel.domain.indicio_review import transferred_indicio_reviews
from tests.application import test_import_backoffice_decisions as candidates
from tests.application import test_import_indicio_decisions as indicios
from tests.fixtures import backoffice_transfers as t
from tests.infra.nodo_revision import (
    WORKER,
    assert_node_tests_pass,
    node_eval_json,
    run_node_script,
)

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]


def test_ca1_sin_traslados_todo_sale_igual() -> None:
    """CA1. Sin traslados, `exportar`, `indicios/exportar` y `campo/exportar` salen byte a byte iguales que hoy, y las importaciones no cambian (tests actuales intactos)."""
    assert_node_tests_pass(r"^H944 CA1:", 1)
    # Los tests actuales de la exportación (#417, #564, #656) y de las importaciones siguen en verde.
    assert_node_tests_pass(r"^H(417|564|656) CA", 10)
    for module in (candidates, indicios):
        module.test_importa_y_cuenta()
    candidates.test_sin_copia_el_grupo_menor_se_rechaza_con_el_mensaje_de_hoy()
    indicios.test_sin_copia_el_grupo_menor_se_rechaza_con_el_mensaje_de_hoy()


def test_ca2_ninguna_copia_sale_ni_cuenta() -> None:
    """CA2. Con traslados, ninguna copia sale en la exportación. Un elemento cuyas decisiones efectivas son todas copias no se exporta y no cuenta en `no_exportados`. La raíz de R2 sobre el id de origen sigue contando como `fuera_del_indice`, como hoy. El `resumen` cuadra con las reglas de ADR 0094 §2."""
    assert_node_tests_pass(r"^H944 CA2:", 2)


def test_ca3_modalidad_de_las_efectivas_y_solo_las_directas() -> None:
    """CA3. Con una copia vigente de X y una directa de Y sobre el elemento actual, la `modalidad` de la exportación sale de las decisiones efectivas (copia y directas, la misma tabla que `resolverExportacion`) y solo se emite la de Y: `doble` si coinciden, y `desempate` con la de Z si Z desempata con nota. En transición, una directa sola sin copia sigue siendo `simple`."""
    assert_node_tests_pass(r"^H944 CA3:", 4)


def test_ca4_importacion_de_candidatos_completa_con_las_copias() -> None:
    """CA4. `importar-decisiones` e `importar-decisiones-indicios` aceptan un grupo de decisiones exportadas más pequeño que su `modalidad` solo si las copias que `curated/` traslada a ese elemento lo completan, con la misma tabla de `check_export_mode`. Por persona gana la exportada. Si no lo completan, el fichero entero se rechaza con el mensaje de hoy, sin valores. Tras importar, `revision-indicios` / `revision-candidatos` dan el estado que daba el Worker. (candidatos)"""
    candidates.test_traslado_completa_la_modalidad_doble_y_solo_se_escribe_la_exportada()
    candidates.test_sin_copia_el_grupo_menor_se_rechaza_con_el_mensaje_de_hoy()
    candidates.test_por_persona_gana_la_exportada_y_no_completa_el_grupo()
    candidates.test_copia_de_huella_caducada_no_completa_el_grupo()
    candidates.test_copia_que_contradice_la_modalidad_se_rechaza()


def test_ca4_importacion_de_indicios_completa_con_las_copias() -> None:
    """CA4. (indicios) Igual que para candidatos: el grupo exportado menor que su modalidad solo vale si las copias vigentes de `curated/` lo completan; por persona gana la exportada; si no, el municipio se rechaza con el mensaje de hoy y el estado tras importar (modalidad) coincide con la exportación."""
    indicios.test_traslado_completa_la_modalidad_doble_y_solo_se_escribe_la_exportada()
    indicios.test_sin_copia_el_grupo_menor_se_rechaza_con_el_mensaje_de_hoy()
    indicios.test_por_persona_gana_la_exportada_y_no_completa_el_grupo()
    indicios.test_copia_de_huella_caducada_no_completa_el_grupo()
    indicios.test_copia_que_contradice_la_modalidad_se_rechaza()


def test_ca5_campo_no_exporta_las_trasladadas() -> None:
    """CA5. `campo/exportar` no exporta las comprobaciones trasladadas y no las cuenta como `huella_caducada` ni como `fuera_del_indice`, salvo la raíz sobre su id de origen, que cuenta como hoy. `importar-campo` no cambia."""
    assert_node_tests_pass(r"^H944 CA5:", 1)


def test_ca6_el_validador_del_worker_acepta_lo_que_genera_la_hija_a() -> None:
    """CA6. Prueba cruzada: un test de pytest genera con la hija A un `traslados_backoffice@1` de fixtures y comprueba que el validador del Worker de la hija B lo acepta. Un fichero alterado (una clave de más) lo rechaza."""
    review_set, checks = t.indicio_scenario()
    present = {t.TARGET, t.SAME_ID, t.SECOND}
    document = domain.backoffice_transfers_document(
        domain.BackofficeTransfers(
            "indicios",
            t.INE,
            domain.carried_indicio_decisions(review_set, present),
            domain.carried_field_checks(checks, "indicios", present),
        )
    )
    assert document["decisiones"] and document["campo"]
    altered = json.loads(json.dumps(document))
    altered["decisiones"][0]["nota"] = "x"
    extra_root = {**document, "extra": 1}
    code = f"""
import {{ validarTraslados }} from "./src/decisiones.js";
import {{ INDICIOS }} from "./src/colecciones.js";
const doc = {json.dumps(document)};
const alterado = {json.dumps(altered)};
const raiz = {json.dumps(extra_root)};
const bien = validarTraslados(doc, INDICIOS, {json.dumps(t.INE)});
console.log(JSON.stringify({{
  acepta: bien !== null,
  decisiones: bien === null ? -1 : [...bien.decisiones.values()].reduce((n, m) => n + m.size, 0),
  campo: bien === null ? -1 : [...bien.campo.values()].reduce((n, m) => n + m.size, 0),
  alterada: validarTraslados(alterado, INDICIOS, {json.dumps(t.INE)}) === null,
  claveDeMas: validarTraslados(raiz, INDICIOS, {json.dumps(t.INE)}) === null,
}}));
"""
    result: Any = node_eval_json(code)
    assert result == {
        "acepta": True,
        "decisiones": len(document["decisiones"]),  # type: ignore[arg-type]
        "campo": len(document["campo"]),  # type: ignore[arg-type]
        "alterada": True,
        "claveDeMas": True,
    }


@pytest.mark.integration
def test_ca7_con_los_datos_reales_la_cola_coincide_con_curated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA7. [integración] Con los datos reales de los cinco municipios, el recuento de caducadas y pendientes de la cola (`mis-decisiones` sobre los índices y los traslados armados, con R2 simulado a partir de las exportaciones de `curated/`) cae en las cifras del problema de #941 y coincide con `revision-indicios` / `revision-candidatos`."""
    base = Path(os.environ.get("H944_BACKOFFICE_DIR", REPO / "data" / "derived" / "backoffice"))
    codes = ("28013", "28043", "28052", "28170", "28180")
    folders = {"indicios": "paquetes_indicios", "candidatos": "paquetes"}
    if not all(
        (base / folders[c] / code / "indice.json").is_file() for c in folders for code in codes
    ):
        pytest.skip("faltan los índices reales de los paquetes en data/derived/backoffice/")
    # `tests/conftest.py` oculta los traslados reales del repo (`_sin_traslados_del_repo`): aquí se
    # necesitan, así que se restaura el lector original (el que envuelve el guardián).
    from parcel_intel.adapters.curated_candidates import transfers as transfer_files

    wrapper = transfer_files._read_files
    if wrapper.__closure__:
        monkeypatch.setattr(transfer_files, "_read_files", wrapper.__closure__[0].cell_contents)
    sources = cli._backoffice_transfer_sources(REPO / "curated")
    summary: list[str] = []
    for code in codes:
        for collection in ("indicios", "candidatos"):
            index = json.loads(
                (base / folders[collection] / code / "indice.json").read_text("utf-8")
            )
            fingerprints = {
                k: v[0] for k, v in domain.index_fingerprints(index, collection).items()
            }
            if collection == "indicios":
                review_set: Any = sources.indicios.reviews(code)
                carried = domain.carried_indicio_decisions(review_set, set(fingerprints))
                reviews = [
                    (r.tramo_id, r.reviewed_by, r.status, r.reviewed_at, r.indicio_sha256)
                    for r in review_set.reviews
                ]
                arrived: Any = transferred_indicio_reviews(review_set)
                copies = {
                    (c.tramo_id, c.reviewed_by.lower()): (c.status, c.reviewed_at, c.indicio_sha256)
                    for target, pairs in arrived.items()
                    if target in fingerprints
                    for c, _ in pairs
                }
            else:
                review_set = sources.candidates.reviews(code)
                carried = domain.carried_candidate_decisions(review_set, set(fingerprints))
                reviews = [
                    (r.candidate_id, r.reviewed_by, r.status, r.reviewed_at, r.candidate_sha256)
                    for r in review_set.reviews
                    if r.reviewed_by is not None and r.origin == "por_revisora"
                ]
                arrived = transferred_candidate_reviews(review_set)
                copies = {
                    (c.candidate_id, c.reviewed_by.lower()): (
                        c.status,
                        c.reviewed_at,
                        c.candidate_sha256,
                    )
                    for target, pairs in arrived.items()
                    if target in fingerprints
                    for c, _ in pairs
                    if c.reviewed_by is not None
                }
            # R2 simulado: las decisiones directas de `curated/` (las que exportó el backoffice).
            entries = [
                {
                    "id": rid,
                    "alias": who,
                    "decidido_en": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "decision": "aprobado" if status == "approved" else "rechazado",
                    "sha": sha,
                }
                for rid, who, status, when, sha in reviews
                if sha is not None and status in ("approved", "rejected")
            ]
            fichero = domain.backoffice_transfers_document(
                domain.BackofficeTransfers(collection, code, carried, ())
            )
            scenario = {
                "coleccion": collection,
                "ine": code,
                "indice": index,
                "traslados": fichero if carried else None,
                "entradas": entries,
            }
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "entrada.json"
                path.write_text(json.dumps(scenario), encoding="utf-8")
                node_out = json.loads(
                    run_node_script(WORKER / "test" / "simular-cola.mjs", str(path))
                )
            worker = {
                (item["id"], alias.lower()): item["vigente"]
                for alias, items in node_out.items()
                for item in items
            }

            # Lo que da `curated/`: por persona la más reciente entre directa y copia, y en empate
            # la copia si la directa no es vigente (ADR 0148 §4). Solo ids del índice.
            expected: dict[tuple[str, str], bool] = {}
            direct: dict[tuple[str, str], tuple[datetime, str | None]] = {}
            for rid, who, status, when, sha in reviews:
                if rid in fingerprints and sha is not None and status in ("approved", "rejected"):
                    key = (rid, who.lower())
                    if key not in direct or direct[key][0] < when:
                        direct[key] = (when, sha)
            for key, (_when, sha) in direct.items():
                expected[key] = sha == fingerprints[key[0]]
            for key, (_, when, sha) in copies.items():
                if key in direct and (
                    direct[key][0] > when
                    or (direct[key][0] == when and direct[key][1] == fingerprints[key[0]])
                ):
                    continue
                expected[key] = sha == fingerprints[key[0]]
            in_index = {k: v for k, v in worker.items() if k[0] in fingerprints}
            assert in_index == expected, (code, collection)
            current = sum(in_index.values())
            stale = len(in_index) - current
            covered = {k[0] for k, v in in_index.items() if v}
            pending = len(fingerprints) - len(covered)
            summary.append(
                f"{code} {collection}: copias {len(carried)}, vigentes {current}, caducadas {stale}, pendientes {pending}"
            )
            if collection == "candidatos":
                resolved, _ = _resolve_all(tuple(fingerprints.items()), review_set)
                stale_ids = {r.candidate_id for r in resolved if r.status == "stale"}
                summary.append(f"  revision-candidatos: {len(stale_ids)} caducados")
    print("\n".join(summary))

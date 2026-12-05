"""Historia #564: API del backoffice para decidir y exportar indicios (rutas y prefijo de R2
propios; §5 del diseño de #513).

La API es JavaScript (`infra/revision-worker/src/`). Cada criterio lanza sus casos de Node
(`H564 CA<n>: …`) con `node --test`, sin red, y exige que pase cada nombre escrito (lección de
#208). CA4 pasa además el guion de escenarios de exportación (`escenarios-exportacion-indicios.mjs`,
que reutilizará la importación) por Python; CA6 compara las constantes compartidas con las de
Python, como #463.
"""

from __future__ import annotations

import json
import re
import tomllib
from typing import Any

import pytest

from parcel_intel.domain.candidate_review import CANDIDATE_TIEBREAKERS, MAX_NOTE_LENGTH
from parcel_intel.domain.human_review import GITHUB_USER_RE
from parcel_intel.domain.public_card import BANNED_WORDS
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from tests.infra.nodo_revision import (
    ROOT,
    WORKER,
    assert_node_tests_pass,
    node_eval_json,
    run_node_script,
    written_case_names,
)

pytestmark = pytest.mark.acceptance

HISTORIA = 564

# Casos de Node escritos hoy por criterio.
CASOS = {1: 2, 2: 3, 3: 2, 4: 4, 5: 2, 6: 4, 7: 1}


def _casos(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert len(escritos) >= CASOS[criterio], (criterio, len(escritos))
    resultado = assert_node_tests_pass(f"^H{HISTORIA} CA{criterio}:", len(escritos))
    faltan = [n for n in escritos if n not in set(resultado.passed)]
    assert not faltan, f"casos escritos que no han pasado: {faltan}"


def test_ca1_una_decision_de_indicio_se_registra_con_su_prefijo_y_metadatos() -> None:
    """CA1. Dada una revisora con rol `revisora`, cuando hace `POST /api/indicios/decisiones` con
    `{municipio, tramo_id, tramo_sha256, decision, nota?}` válido y la huella del índice de
    indicios desplegado, entonces responde `201 {decision_id, decidido_en}` y guarda en R2 un
    `decision_indicio@1` en `decisiones-indicios/<ine>/<tramo_id>/<alias>/<AAAAMMDDTHHMMSSZ>-
    <decision_id>.json` con `customMetadata` `decision`, `sha` y `nota`; `tramo_id` admite el
    sufijo `-N`."""
    _casos(1)


def test_ca2_cada_fallo_da_el_mismo_codigo_que_en_candidatos() -> None:
    """CA2. Dado el mismo orden de comprobaciones del ADR 0089 §2, cuando falla cada paso,
    entonces da el mismo código (`403 sin_permiso`, `415`, `403 origen_no_admitido`, `413`,
    `400 peticion_no_valida` —también con `decision: "dudoso"` o con `candidate_id`—, `422
    nota_no_valida`, `409 huella_caducada`, `404 municipio_desconocido`, `409 revision_completa`,
    `409 conflicto`) sin repetir el cuerpo, la nota ni un alias."""
    _casos(2)


def test_ca3_mis_decisiones_solo_con_lo_propio_los_cerrados_y_las_disputas() -> None:
    """CA3. Dadas decisiones de varias personas sobre un tramo, cuando se pide `GET
    /api/indicios/mis-decisiones?municipio=<ine>`, entonces devuelve `mis_decisiones_indicios@1`
    solo con lo de quien llama (`vigente` frente al índice), los `cerrados` y, solo a la
    desempatadora que no está en la disputa, las `disputas` sin nota."""
    _casos(3)


def test_ca4_exportacion_de_indicios_con_la_tabla_sin_dudoso() -> None:
    """CA4. Dado `GET /api/indicios/exportar?municipio=<ine>` con el rol `exportar`, cuando se
    exporta, entonces sale `exportacion_indicios@1` con la tabla del ADR 0089 §5 sin la fila de
    `dudoso`, sin `nota`, y `resumen` con `tramos_con_decisiones`, `tramos_exportados`,
    `decisiones_exportadas` y `no_exportados` (los cinco motivos, en ese orden). Un escenario por
    fila en `test/escenarios-exportacion-indicios.mjs`."""
    _casos(4)
    papeles = (
        "simple",
        "doble",
        "desempate",
        "una_sola_decision",
        "disputa_sin_desempate",
        "huella_caducada",
        "fuera_del_indice",
        "inconsistente",
    )
    # Ids de tramo con y sin sufijo `-N`; huellas distintas.
    argumento = {
        "tramos": {
            papel: {
                "id": f"{i + 1:016x}" + ("-2" if i % 2 else ""),
                "sha": f"{i + 1:x}" * 64,
            }
            for i, papel in enumerate(papeles)
        },
        "alias": {"a": "revisora-a", "b": "revisora-b", "t": "murcialito"},
    }
    escenarios: dict[str, Any] = json.loads(
        run_node_script(
            WORKER / "test" / "escenarios-exportacion-indicios.mjs", json.dumps(argumento)
        )
    )
    assert set(escenarios) == set(papeles)
    motivos = (
        "una_sola_decision",
        "disputa_sin_desempate",
        "huella_caducada",
        "fuera_del_indice",
        "inconsistente",
    )
    for nombre, escenario in escenarios.items():
        x = escenario["exportacion"]
        assert x["esquema"] == "exportacion_indicios@1", nombre
        assert "nota" not in json.dumps(x), nombre
        assert tuple(x["resumen"]["no_exportados"]) == motivos, nombre
        assert list(x["resumen"])[:3] == [
            "tramos_con_decisiones",
            "tramos_exportados",
            "decisiones_exportadas",
        ], nombre
        for documento in escenario["documentos"]:
            assert documento["esquema"] == "decision_indicio@1", nombre
            assert re.fullmatch(r"[0-9a-f]{16}(-[1-9][0-9]*)?", documento["tramo_id"]), nombre
    for nombre, modalidad in (("simple", "simple"), ("doble", "doble"), ("desempate", "desempate")):
        x = escenarios[nombre]["exportacion"]
        assert {d["modalidad"] for d in x["decisiones"]} == {modalidad}, nombre
        assert x["resumen"]["tramos_exportados"] == 1, nombre
    assert len(escenarios["desempate"]["exportacion"]["decisiones"]) == 3
    for nombre in motivos:
        x = escenarios[nombre]["exportacion"]
        assert x["decisiones"] == [], nombre
        assert x["resumen"]["no_exportados"][nombre] == 1, nombre
        assert x["resumen"]["tramos_exportados"] == 0, nombre


def test_ca5_candidatos_e_indicios_no_se_mezclan_en_el_bucket() -> None:
    """CA5. Dadas decisiones de candidatos e indicios en el mismo bucket, cuando se llama a
    cualquiera de las tres rutas de candidatos, entonces sus respuestas son byte a byte las de
    antes (los tests de #463 y #464 pasan sin tocar sus aserciones) y nunca listan
    `decisiones-indicios/`; y las rutas de indicios nunca listan `decisiones/`."""
    _casos(5)
    for historia in (463, 464):
        escritos = [n for c in range(1, 20) for n in written_case_names(c, historia)]
        assert escritos, historia
        resultado = assert_node_tests_pass(f"^H{historia} CA", len(escritos))
        assert not [n for n in escritos if n not in set(resultado.passed)], historia


def test_ca6_constantes_compartidas_regex_del_tramo_y_tope_de_operaciones() -> None:
    """CA6. Dadas las constantes, cuando se comparan, entonces las compartidas con candidatos
    (nota, referencias, palabras vetadas, alias, desempatadores) siguen casando con Python; la
    regex del `tramo_id` es el literal `^[0-9a-f]{16}(-[1-9][0-9]*)?$` y `MOTIVOS_INDICIOS` el
    orden de CA4; y ninguna petición pasa de 20 operaciones."""
    _casos(6)
    js: Any = node_eval_json(
        """
        import * as d from "./src/decisiones.js";
        import * as c from "./src/colecciones.js";
        process.stdout.write(JSON.stringify({
          max: d.MAX_NOTA,
          referencia: [d.REFERENCIA_RE.source, d.REFERENCIA_RE.flags],
          localizador: [d.LOCALIZADOR_RE.source, d.LOCALIZADOR_RE.flags],
          vetadas: d.PALABRAS_VETADAS,
          alias: d.ALIAS_RE.source,
          desempatadores: d.DESEMPATADORES,
          tramo: c.TRAMO_ID_RE.source,
          motivos: c.MOTIVOS_INDICIOS,
        }));
        """
    )
    assert js["max"] == MAX_NOTE_LENGTH
    assert js["referencia"] == [CADASTRAL_REFERENCE_RE.pattern, ""]
    assert js["localizador"][0] == PARCEL_LOCATOR_RE.pattern
    assert list(js["vetadas"]) == list(BANNED_WORDS)
    assert js["alias"] == f"^{GITHUB_USER_RE.pattern}$"
    assert {x.lower() for x in js["desempatadores"]} == {x.lower() for x in CANDIDATE_TIEBREAKERS}
    assert js["tramo"] == "^[0-9a-f]{16}(-[1-9][0-9]*)?$"
    assert js["motivos"] == [
        "una_sola_decision",
        "disputa_sin_desempate",
        "huella_caducada",
        "fuera_del_indice",
        "inconsistente",
    ]
    for nombre in ("api.js", "decisiones.js", "colecciones.js"):
        texto = (WORKER / "src" / nombre).read_text(encoding="utf-8")
        assert "console." not in texto, nombre
        codigo = re.sub(r"(?m)^\s*//.*$", "", texto)
        assert re.search(r"(?<![.\w])fetch\s*\(", codigo) is None, nombre
        for usado in re.findall(r"env\.([A-Z_]+)", texto):
            assert usado in {"ASSETS", "DECISIONES", "REVISION_DOBLE"}, (nombre, usado)


def test_ca7_sin_variable_secreto_binding_ni_bucket_nuevos() -> None:
    """CA7. Dado el Worker, cuando se revisa, entonces no hay variable, secreto, binding ni
    bucket nuevo; `wrangler.toml` no cambia."""
    _casos(7)
    config = tomllib.loads((WORKER / "wrangler.toml").read_text(encoding="utf-8"))
    assert config["vars"] == {"REVISION_DOBLE": "0"}
    assert config["r2_buckets"] == [
        {"binding": "DECISIONES", "bucket_name": "paso-comun-revision", "jurisdiction": "eu"}
    ]
    assert "kv_namespaces" not in config and "d1_databases" not in config
    readme = (WORKER / "README.md").read_text(encoding="utf-8")
    assert "/api/indicios/exportar" in readme
    assert "decisiones-indicios/" in readme
    assert (ROOT / "docs" / "lessons" / "LESSONS.md").is_file()

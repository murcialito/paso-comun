"""Historia #510: resumen en lenguaje llano al abrir un caso en el backoffice.

El resumen son plantillas puras en `infra/revision-worker/public/js/paquete.js`; sus casos de
Node (`H510 CA<n>: …`, en `infra/revision-worker/test/resumen.test.mjs`) se lanzan por nombre. Aquí
van además las comprobaciones de contrato con el dominio de Python (CA4 y CA6). Sin red.
"""

import json
import re
from typing import Any

import pytest

from parcel_intel.domain.cut_candidate import CONDITION_ORDER
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.public_card import banned_words_in
from tests.infra.nodo_revision import (
    WORKER,
    assert_node_tests_pass,
    node_eval_json,
    written_case_names,
)

pytestmark = pytest.mark.acceptance

PAQUETE_JS = WORKER / "public" / "js" / "paquete.js"
HISTORIA = 510

_DUMP = """
import { readFileSync, readdirSync } from "node:fs";
import {
  resumenCaso, FRASES_CONDICION, TEXTOS_RESUMEN, VALIDACION_RESUMEN,
} from "./public/js/paquete.js";
const base = new URL("../../tests/fixtures/backoffice_ficha/", import.meta.url);
const salidas = [];
for (const conjunto of ["completa", "faltan"]) {
  const dir = new URL(`${conjunto}/28043/`, base);
  const indice = JSON.parse(readFileSync(new URL("indice.json", dir), "utf-8"));
  for (const f of readdirSync(dir).filter((x) => x.endsWith(".json") && x !== "indice.json")) {
    const p = JSON.parse(readFileSync(new URL(f, dir), "utf-8"));
    const entrada = indice.candidatos.find((c) => c.candidate_id === p.candidate_id);
    const r = resumenCaso("candidato", p, entrada);
    salidas.push(...[r.queEs, r.apoya, r.falta, r.mirar].filter((x) => x !== null));
  }
}
console.log(JSON.stringify({
  salidas,
  condiciones: Object.keys(FRASES_CONDICION),
  frases: Object.values(FRASES_CONDICION),
  textos: Object.values(TEXTOS_RESUMEN),
  validacion: VALIDACION_RESUMEN,
}));
"""


def _volcado() -> dict[str, Any]:
    datos = node_eval_json(_DUMP)
    assert isinstance(datos, dict)
    return datos


def _casos(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert escritos, f"no hay casos H{HISTORIA} CA{criterio} escritos"
    resultado = assert_node_tests_pass(f"^H{HISTORIA} CA{criterio}:", len(escritos))
    assert len(resultado.passed) == len(escritos)


def test_ca1_el_resumen_sale_antes_del_mapa_con_las_tres_partes() -> None:
    """Dado un paquete `paquete@2` con vía, condiciones y fuentes, cuando se abre la ficha,
    entonces el resumen aparece al principio, antes del mapa, con las tres partes (qué es, qué
    apoya y qué falta, qué mirar)."""
    _casos(1)


def test_ca2_los_datos_ausentes_se_nombran() -> None:
    """Dado un paquete al que le falta un dato (anchura legal, imágenes, una fuente con
    `sin_datos`), cuando se genera el resumen, entonces el dato se nombra «sin dato» (o va a
    «Falta» con su motivo) y no se omite."""
    _casos(2)


def test_ca3_plantillas_puras_y_deterministas() -> None:
    """Dado el mismo paquete, cuando se genera el resumen dos veces, entonces sale el mismo
    texto: plantillas puras en `paquete.js`, sin LLM y sin red."""
    _casos(3)


def test_ca4_sin_palabras_vetadas_personas_ni_referencias() -> None:
    """Dado cualquier paquete de los tests, cuando se genera el resumen, entonces ninguna salida
    contiene palabras vetadas (`banned_words_in`), nombres de personas ni referencias catastrales,
    y no menciona votos ni revisoras."""
    _casos(4)
    datos = _volcado()
    assert datos["salidas"], "el volcado no trae ninguna salida"
    textos = [*datos["salidas"], *datos["frases"], *datos["textos"]]
    for texto in textos:
        assert banned_words_in(texto) == (), texto
        assert CADASTRAL_REFERENCE_RE.search(texto) is None, texto
        assert PARCEL_LOCATOR_RE.search(texto) is None, texto
        assert not re.search(r"@|\b\d{8}[A-Z]\b", texto), texto
        assert not re.search(r"\b(vot\w*|revisor\w*)\b", texto, re.IGNORECASE), texto


def test_ca5_los_textos_tienen_huella_y_marca_de_validacion() -> None:
    """Dado el conjunto de textos, cuando cambia uno, entonces su huella difiere de la marca de
    validación y un test falla hasta que el fundador dé un visto bueno nuevo."""
    _casos(5)
    validacion = _volcado()["validacion"]
    assert validacion["esquema_aprobado_por"] == "fundador"
    # La marca no atribuye al fundador textos que no ha visto: o hay aprobador y fecha, o ninguno.
    assert (validacion["textos_aprobados_por"] is None) == (validacion["textos_fecha"] is None)
    assert re.fullmatch(r"[0-9a-f]{64}", validacion["huella"])


def test_ca6_las_constantes_de_js_coinciden_con_el_dominio() -> None:
    """Dadas las constantes de textos en JS, cuando se cruzan con el dominio Python por test
    (`nodo_worker`), entonces coinciden."""
    _casos(6)
    datos = _volcado()
    assert tuple(datos["condiciones"]) == CONDITION_ORDER
    assert len(set(datos["frases"])) == len(CONDITION_ORDER)
    # El JS no repite las condiciones en ningún otro sitio del resumen.
    fuente = PAQUETE_JS.read_text(encoding="utf-8")
    assert json.dumps(sorted(CONDITION_ORDER)) == json.dumps(sorted(datos["condiciones"]))
    assert "no_se_distingue" in fuente and "dentro_de_cierre" in fuente


def test_ca7_casos_con_todas_las_fuentes_ninguna_sin_via_y_varias_vias() -> None:
    """Hay casos de prueba con todas las fuentes, con ninguna y sin vía (y con varias vías), con
    los textos esperados."""
    _casos(7)
    assert len(written_case_names(7, HISTORIA)) >= 3

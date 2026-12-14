# ruff: noqa: E501
# Las docstrings copian literalmente los criterios de la issue y pasan de 100 columnas.
"""Historia #773: colección `franjas` en la API del backoffice (decidir, exportar; ADR 0135 §4).

La API es JavaScript (`infra/revision-worker/src/`). Cada criterio lanza sus casos de Node
(`H773 CA<n>: …`) con `node --test`, sin red, y exige que pase cada nombre escrito (lección de #208).
"""

import json

import pytest

from parcel_intel.domain.strip_package import (
    STRIP_ID_RE,
    STRIP_ITEM_ID_RE,
    WITHDRAWN_STRIP_ID_RE,
    queue_signals,
)
from tests.infra.nodo_revision import (
    assert_node_tests_pass,
    node_eval_json,
    written_case_names,
)

pytestmark = pytest.mark.acceptance

HISTORIA = 773
CASOS = {1: 1, 2: 2, 3: 2, 5: 1}


def _casos(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert len(escritos) >= CASOS[criterio], (criterio, len(escritos))
    resultado = assert_node_tests_pass(f"^H{HISTORIA} CA{criterio}:", len(escritos))
    faltan = [n for n in escritos if n not in set(resultado.passed)]
    assert not faltan, f"casos escritos que no han pasado: {faltan}"


def test_ca1_post_franjas_decisiones_guarda_con_la_clave_de_cuatro_niveles() -> None:
    """CA1. `POST /api/franjas/decisiones` con `{decision, franja_id, franja_sha256, municipio, nota}` guarda en `decisiones-franjas/<ine>/<senal>/<pieza>/<alias>/<momento>-<hash16>.json`, solo si `franja_id` cumple `STRIP_ID_RE` y la huella es la del índice desplegado. Solo admite `aprobado` o `rechazado`; un rechazo sin nota se rechaza."""
    _casos(1)


def test_ca2_mis_decisiones_mi_nota_y_exportar_siguen_las_reglas_de_indicios() -> None:
    """CA2. `GET /api/franjas/mis-decisiones`, `/api/franjas/mi-nota` y `/api/franjas/exportar` responden con `mis_decisiones_franjas@1`, `mi_nota_franja@1` y `exportacion_franjas@1`. Siguen las reglas de `indicios`: doble revisión por `revisoras.json`; no salen la huella caducada, la disputa sin desempate, una sola decisión con régimen doble ni un elemento fuera del índice o inconsistente (`MOTIVOS_INDICIOS`)."""
    _casos(2)


def test_ca3_id_con_coma_y_guion_y_colecciones_separadas() -> None:
    """CA3. Una pieza cuyo id lleva «,n» y «-k» (p. ej. `parcela_en_franja/2804301,2-3`) se guarda, se lista y se exporta. Una lista bajo `decisiones-franjas/` no ve objetos de `decisiones/` ni de `decisiones-indicios/`, ni a la inversa."""
    _casos(3)


@pytest.mark.integration
def test_ca4_las_otras_colecciones_responden_igual() -> None:
    """CA4. [integración] Las respuestas de `candidatos`, `indicios` y `campo` siguen igual byte a byte: los tests existentes pasan sin cambiar una aserción."""
    for historia in (463, 464, 564, 656, 760):
        escritos = [n for c in range(1, 20) for n in written_case_names(c, historia)]
        if not escritos:
            continue
        resultado = assert_node_tests_pass(f"^H{historia} CA", len(escritos))
        faltan = [n for n in escritos if n not in set(resultado.passed)]
        assert not faltan, (historia, faltan)


def test_ca5_los_errores_no_repiten_valores_y_la_nota_se_valida_como_en_indicios() -> None:
    """CA5. Ningún mensaje de error repite un valor recibido. Una nota con forma de referencia catastral, localizador o `@` se rechaza como en `indicios`."""
    _casos(5)


def test_ca6_las_senales_de_colecciones_js_son_las_de_queue_signals() -> None:
    """CA6. La lista de señales de `STRIP_ID_RE` en `colecciones.js` es la de `queue_signals()` en Python, y un test de pytest las compara."""
    casos = [
        f"{senal}/{pieza}"
        for senal in queue_signals()
        for pieza in ("2804301", "2804301,2", "2804301-3", "2804301,2-3", "ABCDEFG-12")
    ] + ["otra/2804301", "parcela_en_franja/280430", "parcela_en_franja/2804301/x"]
    # #784 CA7: la lista de ids admitidos incluye el trozo retirado; se compara también su expresión
    # y la unión (la de las señales sigue siendo `STRIP_ID_RE`, sin cambios).
    retirados = [
        f"retirado/{pieza}/{k}"
        for pieza in ("2804301", "2804301,2-3", "ABCDEFG-12")
        for k in ("1", "9999")
    ] + [
        "retirado/2804301/0",
        "retirado/2804301/10000",
        "retirado/2804301/01",
        "retirado/2804301",
        "retirado/2804301/1/2",
        "retirado/280430/1",
    ]
    todos = casos + retirados
    js = node_eval_json(
        "import { SENALES_FRANJA, STRIP_ID_RE, STRIP_ITEM_ID_RE, WITHDRAWN_STRIP_ID_RE } "
        "from './src/colecciones.js';\n"
        f"const casos = {json.dumps(todos)};\n"
        "process.stdout.write(JSON.stringify({ senales: SENALES_FRANJA, "
        "res: casos.map((c) => STRIP_ID_RE.test(c)), "
        "retirado: casos.map((c) => WITHDRAWN_STRIP_ID_RE.test(c)), "
        "union: casos.map((c) => STRIP_ITEM_ID_RE.test(c)) }));"
    )
    assert isinstance(js, dict)
    assert js["senales"] == list(queue_signals())
    assert js["res"] == [STRIP_ID_RE.fullmatch(c) is not None for c in todos]
    assert js["retirado"] == [WITHDRAWN_STRIP_ID_RE.fullmatch(c) is not None for c in todos]
    assert js["union"] == [STRIP_ITEM_ID_RE.fullmatch(c) is not None for c in todos]

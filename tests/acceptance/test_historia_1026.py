"""Historia #1026: una fila por grupo de tramos contenidos en la cola de indicios del backoffice (hija C de #1018).

Los casos de Node viven en `infra/revision-worker/test/grupos-cola.test.mjs` (`H1026 CA<n>`).
Los docstrings copian los criterios.
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import pytest

from parcel_intel.domain import indicio_group_review_texts as module
from parcel_intel.domain.indicio_group_review_texts import INDICIO_GROUP_REVIEW_TEXTS
from parcel_intel.domain.public_card import banned_words_in
from tests.infra.nodo_revision import assert_node_tests_pass, node_eval_json, written_case_names

pytestmark = pytest.mark.acceptance


def test_ca1_una_sola_fila_en_la_posicion_del_largo() -> None:
    """CA1. (CA7 de la madre) Dado un `grupos.json` válido y el interruptor encendido en el test, cuando se construye la cola por municipio y la del ámbito, entonces el grupo sale en una sola fila en la posición del largo, con su rótulo, la marca «2 fuentes» y el enlace a la ficha del largo. Va a cruce de cauce o a informativo si lo es cualquiera de los dos, y la partición estable no cambia."""
    assert len(written_case_names(1, 1026)) == 1
    assert_node_tests_pass(r"^H1026 CA1:", 1)


def test_ca2_estado_de_grupo_un_caso_por_regla() -> None:
    """CA2. Estado de grupo para quien mira, con un caso por regla: `conflicto` si sus decisiones vigentes difieren entre los dos tramos, o, solo para quien desempata, si `conflictos_grupo` lo trae. Su decisión, con `incompleto` y el texto «en 1 de 2 tramos», si solo la tiene en uno. Si no, caducada > en disputa > completo (solo si lo están los dos) > pendiente. `conflicto` solo aparece en el resumen si hay grupos."""
    assert len(written_case_names(2, 1026)) == 1
    assert_node_tests_pass(r"^H1026 CA2:", 1)


def test_ca3_las_copias_trasladadas_cuentan_igual() -> None:
    """CA3. (CA9 de la madre, cola) Dadas copias trasladadas en `mis-decisiones` (#942–#944), entonces cuentan en el estado de grupo igual que las directas."""
    assert len(written_case_names(3, 1026)) == 1
    assert_node_tests_pass(r"^H1026 CA3:", 1)


def test_ca4_solo_pendientes_muestra_conflicto_e_incompleto() -> None:
    """CA4. Con «Solo pendientes», un grupo `conflicto` o `incompleto` se muestra."""
    assert len(written_case_names(4, 1026)) == 1
    assert_node_tests_pass(r"^H1026 CA4:", 1)


def test_ca5_sin_grupos_o_apagado_la_cola_es_la_de_siempre() -> None:
    """CA5. (CA10 de la madre, cola) Dado un `grupos.json` ausente o que no vale, entonces la cola es la de siempre. Con `CONFIG.grupos.activo` en `false`, no se pide `grupos.json` y las rutas pedidas, la cola y su DOM son byte a byte los de antes."""
    assert len(written_case_names(5, 1026)) == 1
    assert_node_tests_pass(r"^H1026 CA5:", 1)


def test_ca6_textos_copia_exacta_marca_vacia_y_interruptor_a_la_par() -> None:
    """CA6. Dados los textos de `domain/indicio_group_review_texts.py`, entonces su copia `TEXTOS_GRUPOS` en `config.js` es idéntica (test). La marca `INDICIO_GROUP_REVIEW_TEXT_VALIDATION` está vacía y el interruptor apagado, a la par (test). Los textos pasan el veto de palabras."""
    assert len(written_case_names(6, 1026)) == 1
    assert_node_tests_pass(r"^H1026 CA6:", 1)
    copy = node_eval_json(
        "import { TEXTOS_GRUPOS } from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify(TEXTOS_GRUPOS));"
    )
    assert copy == INDICIO_GROUP_REVIEW_TEXTS
    for text in INDICIO_GROUP_REVIEW_TEXTS.values():
        assert banned_words_in(text) == ()
    active = node_eval_json(
        "import { CONFIG } from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify(CONFIG.grupos.activo));"
    )
    mark = module.INDICIO_GROUP_REVIEW_TEXT_VALIDATION
    assert mark is None
    assert active is False
    # A la par: el interruptor solo puede estar encendido con marca de la huella de hoy.
    assert active == (
        mark is not None and mark.text_hash == module.compute_indicio_group_review_text_hash()
    )

"""Historia #712: decisiones de elementos que ya no existen y filtro «a revisar de nuevo».

Los casos de Node (`H712 CA<n>: …`, en `infra/revision-worker/test/cola.test.mjs`) se lanzan por
nombre con `node --test`, sin red, y se exige que pase cada nombre escrito (lección de #208).
"""

from __future__ import annotations

import pytest

from tests.infra.nodo_revision import WORKER, assert_node_tests_pass, written_case_names

pytestmark = pytest.mark.acceptance

HISTORIA = 712
CONFIG = WORKER / "public" / "js" / "config.js"
CASOS = {1: 2, 2: 1, 3: 1, 4: 2, 5: 1, 6: 2, 7: 1}


def _casos(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert len(escritos) >= CASOS[criterio], (criterio, len(escritos))
    resultado = assert_node_tests_pass(f"^H{HISTORIA} CA{criterio}:", len(escritos))
    faltan = [n for n in escritos if n not in set(resultado.passed)]
    assert not faltan, f"casos escritos que no han pasado: {faltan}"


def test_ca1_aviso_con_recuento_de_decisiones_de_elementos_que_ya_no_existen() -> None:
    """CA1. Dada la respuesta de `mis-decisiones` con N > 0 decisiones propias cuyo id no está en el
    índice de la cola, cuando se monta la cola (candidatos y tramos), entonces aparece el aviso con
    el texto aprobado y N, sin listar ids."""
    _casos(1)
    texto = CONFIG.read_text(encoding="utf-8")
    assert (
        "{n} de tus decisiones son de elementos que ya no existen o cambiaron de identificador; "
        "no se pueden volver a abrir desde aquí"
    ) in texto


def test_ca2_sin_huerfanas_o_sin_api_no_hay_aviso() -> None:
    """CA2. Dado N = 0, o la API sin respuesta (`mis` nulo), entonces no aparece el aviso."""
    _casos(2)


def test_ca3_la_caducada_con_id_en_el_indice_no_cuenta_en_el_aviso() -> None:
    """CA3. Dada una decisión propia con id presente en el índice y `vigente: false`, entonces no
    cuenta en el aviso (sigue como «Caducada» en su fila)."""
    _casos(3)


def test_ca4_casilla_solo_a_revisar_de_nuevo() -> None:
    """CA4. Dada la cola con decisiones disponibles, entonces hay una casilla «Solo a revisar de
    nuevo» junto a «Solo pendientes»; marcada, deja visibles solo las filas «Caducada» y oculta el
    resto; desmarcada, las muestra todas. Sin decisiones disponibles no se muestra."""
    _casos(4)
    assert 'soloRevisar: "Solo a revisar de nuevo"' in CONFIG.read_text(encoding="utf-8")


def test_ca5_marcar_una_casilla_desmarca_la_otra() -> None:
    """CA5. Dadas las dos casillas, marcar una desmarca la otra (nunca se ocultan todas las filas
    por combinarlas)."""
    _casos(5)


def test_ca6_estados_y_recuentos_sin_cambios() -> None:
    """CA6. Dados los estados y recuentos existentes, entonces no cambian (los textos de estado
    siguen igual)."""
    _casos(6)


def test_ca7_igual_en_candidatos_y_en_tramos() -> None:
    """CA7. El aviso y el filtro funcionan igual en la cola de candidatos y en la de tramos."""
    _casos(7)

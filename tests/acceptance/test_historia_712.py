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
CASOS = {1: 2, 2: 1, 3: 1}


def _casos(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert len(escritos) >= CASOS[criterio], (criterio, len(escritos))
    resultado = assert_node_tests_pass(f"^H{HISTORIA} CA{criterio}:", len(escritos))
    faltan = [n for n in escritos if n not in set(resultado.passed)]
    assert not faltan, f"casos escritos que no han pasado: {faltan}"


def test_ca1_aviso_con_recuento_de_decisiones_de_elementos_que_ya_no_existen() -> None:
    """CA1. Cola de candidatos y de tramos: un aviso con recuento «{n} de tus decisiones son de
    elementos que ya no existen o cambiaron de identificador; no se pueden volver a abrir desde
    aquí», sin listar ids y visible solo si N > 0."""
    _casos(1)
    texto = CONFIG.read_text(encoding="utf-8")
    assert (
        "{n} de tus decisiones son de elementos que ya no existen o cambiaron de identificador; "
        "no se pueden volver a abrir desde aquí"
    ) in texto


def test_ca2_filtro_solo_a_revisar_de_nuevo() -> None:
    """CA2. Filtro «Solo a revisar de nuevo» junto al de «solo pendientes»: muestra las filas
    «Caducada»."""
    _casos(2)
    assert 'soloRevisar: "Solo a revisar de nuevo"' in CONFIG.read_text(encoding="utf-8")


def test_ca3_no_se_cambian_textos_de_estado_ni_se_enlaza_el_id_viejo() -> None:
    """CA3. No se cambian los textos de estado ya aprobados; no se enlaza el id viejo con el nuevo
    (sin heurística geométrica)."""
    _casos(3)

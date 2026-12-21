"""Historia #848 — botones de rechazo rápido con motivo predefinido en el backoffice.

La interfaz es JavaScript: sus casos de Node (`H848 CA<n>: …`, en
`infra/revision-worker/test/motivos-rapidos.test.mjs`) se lanzan por nombre con `node --test`,
sin red, y se exige que pase cada nombre escrito (lección de #208).
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import pytest

from tests.infra.nodo_revision import assert_node_tests_pass, written_case_names

pytestmark = pytest.mark.acceptance

HISTORIA = 848


def _casos(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert len(escritos) >= 1, criterio
    assert_node_tests_pass(rf"^H{HISTORIA} CA{criterio}:", len(escritos))


def test_ca1_grupo_de_motivos_rapidos_en_la_ficha() -> None:
    """CA1. Dado que abro la ficha de un tramo a verificar, un indicio o una franja (también un trozo retirado) sin decisión cerrada, cuando miro «Tu decisión», entonces veo un grupo «Motivos rápidos de rechazo» con un botón por cada motivo de la lista, junto a la nota."""
    _casos(1)


def test_ca2_motivo_con_nota_vacia_rellena_sin_enviar() -> None:
    """CA2. Dado un motivo rápido, cuando lo pulso con la nota vacía, entonces la nota pasa a ser exactamente el texto del motivo, el contador se actualiza, el foco queda en «Rechazar» y no se envía ninguna petición."""
    _casos(2)


def test_ca3_sustituye_o_anade_en_linea_nueva() -> None:
    """CA3. Dado que la nota está vacía o es otro motivo rápido, cuando pulso un motivo, entonces lo sustituye; dado que la nota tiene texto propio, entonces el motivo se añade en una línea nueva y el texto propio se conserva."""
    _casos(3)


def test_ca4_nota_larga_no_cambia() -> None:
    """CA4. Dado que añadir el motivo superaría los 500 caracteres, cuando lo pulso, entonces la nota no cambia y sale el aviso fijo de nota larga."""
    _casos(4)


def test_ca5_rechazar_envia_por_el_flujo_de_siempre() -> None:
    """CA5. Dado un motivo puesto, cuando pulso «Rechazar», entonces se envía la decisión `rechazado` con esa nota por el flujo y la validación de siempre (sin cambio de esquema ni de rutas)."""
    _casos(5)


def test_ca6_motivos_no_aprueban_y_pasan_la_comprobacion_del_worker() -> None:
    """CA6. Los motivos no activan «Aprobar» ni «Dudoso»; ningún motivo contiene referencias de parcela ni palabras vetadas del Worker (test que pasa cada motivo por la misma comprobación)."""
    _casos(6)


def test_ca7_teclado_y_accesibilidad() -> None:
    """CA7. Teclado y accesibilidad como el resto de la ficha: `fieldset` con `legend`, botones `type="button"` con objetivo táctil de `--tap`, operables con Tab y Enter o espacio, y se deshabilitan mientras se envía."""
    _casos(7)


def test_ca8_decision_cerrada_oculta_el_grupo() -> None:
    """CA8. Con la decisión cerrada (revisión completa), el grupo no se ve, como el resto del formulario."""
    _casos(8)

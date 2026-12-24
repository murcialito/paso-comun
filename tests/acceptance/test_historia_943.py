"""Aceptación de la historia #943 (hija B de #941, ADR 0164): el Worker muestra vigentes las
decisiones trasladadas en cola, ficha y campo.

Cada criterio lo cubren los tests de Node de `infra/revision-worker/test/traslados.test.mjs`
(`H943 CA<k>: …`), con dobles de ASSETS y de R2; ninguno toca la red."""

# ruff: noqa: E501  (las docstrings copian el criterio literal)

import pytest

from tests.infra.nodo_revision import assert_node_tests_pass

pytestmark = pytest.mark.acceptance


def test_ca1_cola_y_ficha_muestran_la_copia_vigente() -> None:
    """CA1. Dado un elemento (indicio o candidato) con una copia trasladada de la revisora X y la huella del índice igual a la de la copia, cuando X abre la cola y la ficha, entonces `mis-decisiones` da para ese id `vigente: true` con su decisión y calificativos, y `mi-nota` da la decisión y la nota de la decisión raíz en R2 (`origen.id`, mismo alias e instante), con la huella de destino. La decisión raíz no sale como propia sobre el id de origen, así que no cuenta como huérfana."""
    assert_node_tests_pass(r"^H943 CA1:", 3)


def test_ca2_mismo_id_la_copia_gana_a_la_caducada() -> None:
    """CA2. Mismo id con huella nueva (origen = destino): la copia gana a la directa caducada de la que sale, aunque tengan el mismo instante, y el elemento deja de contar como caducado."""
    assert_node_tests_pass(r"^H943 CA2:", 1)


def test_ca3_copia_con_huella_distinta_sale_caducada() -> None:
    """CA3. Copia cuya huella de destino ya no es la del índice: sale `vigente: false` (caducada), como una directa."""
    assert_node_tests_pass(r"^H943 CA3:", 1)


def test_ca4_la_mas_reciente_y_el_empate() -> None:
    """CA4. Por persona, cuenta la más reciente entre la directa de R2 sobre el id actual y la copia; en empate, la directa si es vigente y si no, la copia. Una decisión nueva en el backoffice sobre el elemento actual gana a la trasladada si es más reciente."""
    assert_node_tests_pass(r"^H943 CA4:", 2)


def test_ca5_cierre_y_disputa_cuentan_las_copias() -> None:
    """CA5. Cierre y desempate: `decidir` (puerta, `revision_completa`), `cerrados` y `disputas` de `mis-decisiones` cuentan las copias vigentes como decisiones de otra persona, igual que una directa. La revisora X no puede volver a abrir un caso cerrado con su copia y la de otra."""
    assert_node_tests_pass(r"^H943 CA5:", 2)


def test_ca6_campo_vigente_sin_la_raiz() -> None:
    """CA6. Campo: `mis-registros` da vigente la comprobación trasladada de la revisora (por colección e id) y no lista la raíz. Registrar una comprobación nueva no cambia."""
    assert_node_tests_pass(r"^H943 CA6:", 2)


def test_ca7_lo_no_trasladado_sigue_como_hoy() -> None:
    """CA7. Lo no trasladado sigue como hoy: una decisión de R2 sobre un id de origen que ninguna copia toma como raíz (una huérfana de `sin_traslado`, o una decisión posterior a la exportación) sigue saliendo como propia no vigente sobre su id. Sin fichero de traslados, cada respuesta sale byte a byte igual que antes (los tests actuales no cambian)."""
    assert_node_tests_pass(r"^H943 CA7:", 3)


def test_ca8_fichero_invalido_se_ignora_entero() -> None:
    """CA8. Un fichero de traslados que no valida (esquema, municipio o colección distintos, clave desconocida, id, huella, alias, decisión, calificativo, instante o mes mal formados, o más de 2.000.000 bytes) se ignora entero: el Worker responde como sin traslados y nunca repite un valor."""
    assert_node_tests_pass(r"^H943 CA8:", 4)


def test_ca9_exportar_no_cambia() -> None:
    """CA9. `exportar` y `campo/exportar` no cambian en esta hija: siguen resolviendo solo las directas de R2 (la hija C los adapta)."""
    assert_node_tests_pass(r"^H943 CA9:", 1)

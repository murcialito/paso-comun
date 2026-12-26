"""Aceptación de la historia #1078 (hija 1 de #1077): la exportación del Worker emite las raíces
de las copias de tanda con `raices_tanda=1`.

Los criterios los cubren los tests de Node de `infra/revision-worker/test/raices-tanda.test.mjs`
(`H1078 CA<k>: …`), con dobles de ASSETS y de R2; ninguno toca la red."""

# ruff: noqa: E501  (las docstrings copian el criterio literal)

import pytest

from tests.infra.nodo_revision import assert_node_tests_pass

pytestmark = pytest.mark.acceptance


def test_ca1_sin_parametro_identico() -> None:
    """CA1. Sin `raices_tanda=1`, las respuestas de `/api/indicios/exportar` y `/api/campo/exportar` son idénticas byte a byte a las de hoy (fixture actual en verde)."""
    assert_node_tests_pass(r"^H1078 CA1:", 1)


def test_ca2_raices_de_copias_efectivas() -> None:
    """CA2. Con `raices_tanda=1` en un municipio con mapa de tanda válido, un elemento que resuelve emite sus directas y, por cada copia de tanda efectiva, la entrada raíz de R2 con su `tramo_id` de origen, su huella de origen, su `decision_id` real, `decision`, `revisora`, `decidido_en`, calificativos y motivo si los hay, y la `modalidad` del destino. Un elemento cuyas efectivas son todas copias de tanda también se emite así."""
    assert_node_tests_pass(r"^H1078 CA2:", 1)


def test_ca3_sin_mapa_o_traslados_backoffice() -> None:
    """CA3. Con `raices_tanda=1` en un municipio sin mapa, o con un mapa que no vale, la respuesta es la de siempre. Las copias de `traslados_backoffice@1` nunca emiten raíz."""
    assert_node_tests_pass(r"^H1078 CA3:", 1)


def test_ca4_no_exportados_igual() -> None:
    """CA4. `resumen.no_exportados` sigue contando con la regla de siempre. Las raíces emitidas no suman a `fuera_del_indice`."""
    assert_node_tests_pass(r"^H1078 CA4:", 1)


def test_ca5_campo_emite_raiz() -> None:
    """CA5. El campo: con `raices_tanda=1`, `/api/campo/exportar` emite el registro raíz (id y huella de origen) de cada copia de campo de tanda efectiva."""
    assert_node_tests_pass(r"^H1078 CA5:", 1)


def test_ca6_decision_id_no_sale_al_navegador() -> None:
    """CA6. El `decision_id` de la raíz se guarda en el objeto interno de la copia y no aparece en ninguna respuesta servida al navegador (cola, ficha, mis decisiones). Lo comprueba un test."""
    assert_node_tests_pass(r"^H1078 CA6:", 1)


def test_ca7_cadena_de_8_y_dos_generaciones() -> None:
    """CA7. Prueba con una cadena de 8 orígenes y con dos personas que decidieron sobre generaciones distintas del mismo destino."""
    assert_node_tests_pass(r"^H1078 CA7:", 1)

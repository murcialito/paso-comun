"""Historia #457: la ficha del indicio muestra las imágenes «antes y ahora».

La lógica se prueba con los tests de módulo de `tests/site/visor.test.mjs` (prefijo «H457 CAn»).
Las capturas de CA6 son comprobación manual del diseñador; aquí se comprueba lo automatizable
(texto alternativo, lenguaje).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.site.nodo import assert_node_tests_pass

pytestmark = pytest.mark.acceptance


def test_ca1_ficha_con_dos_epocas_trazo_y_atribucion(tmp_path: Path) -> None:
    """CA1. Dado un indicio cuyo fichero lleva el bloque de #456, cuando se abre su ficha, entonces
    aparece la sección «Imágenes de comparación» con las dos épocas, el trazo dibujado, el año y
    la atribución literal de cada imagen."""
    assert_node_tests_pass("H457 CA1:", tmp_path)


def test_ca2_aviso_literal_visible(tmp_path: Path) -> None:
    """CA2. Dado ese bloque, entonces la ficha muestra el aviso literal aprobado por el fundador,
    visible junto a las imágenes (no oculto en un desplegable)."""
    assert_node_tests_pass("H457 CA2:", tmp_path)


def test_ca3_epoca_omitida_declarada(tmp_path: Path) -> None:
    """CA3. Dado un bloque con una época omitida («sin cobertura de ese vuelo»), entonces la ficha
    muestra esa omisión declarada en lugar de un hueco."""
    assert_node_tests_pass("H457 CA3:", tmp_path)


def test_ca4_sin_bloque_o_invalido(tmp_path: Path) -> None:
    """CA4. Dado un indicio sin bloque (o con uno que no valida), entonces la ficha no muestra la
    sección ni falla, y no se pinta nada con URL o atribución fuera de la lista blanca."""
    assert_node_tests_pass("H457 CA4:", tmp_path)


def test_ca5_candidatos_sin_cambios(tmp_path: Path) -> None:
    """CA5. Dado un tramo a verificar, entonces su ficha sigue igual (todas las ventanas y épocas,
    sin el aviso de imágenes limitadas); la lógica de candidatos no se rompe."""
    assert_node_tests_pass("H457 CA5:", tmp_path)


def test_ca6_accesible_y_lenguaje_de_indicio(tmp_path: Path) -> None:
    """CA6. La sección es accesible (texto alternativo, orden de lectura, teclado) y se ve bien en
    móvil y escritorio; el lenguaje es de indicio, sin nombrar fincas ni propietarios. Se
    comprueba con capturas del navegador."""
    assert_node_tests_pass("H457 CA6:", tmp_path)

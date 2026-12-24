"""Historia #974: las etiquetas del mapa de tramos e indicios se pueden pinchar (tests «H974 CAn»)."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.site.nodo import assert_node_tests_pass

pytestmark = pytest.mark.acceptance


def test_ca1_pulsar_rotulo_abre_lo_mismo_que_la_linea(tmp_path: Path) -> None:
    """CA1. Dado un rótulo visible, cuando se pulsa, entonces abre lo mismo que pulsar su línea
    (ficha, selección, enlace)."""
    assert_node_tests_pass("H974 CA1", tmp_path)


def test_ca2_rotulo_es_un_boton_accesible(tmp_path: Path) -> None:
    """CA2. El rótulo es un control accesible: `role="button"`, nombre accesible con el texto del
    rótulo y el nombre del tramo/indicio si se conoce, foco con `tabindex="0"` y anillo de foco."""
    assert_node_tests_pass("H974 CA2", tmp_path)


def test_ca3_teclado_intro_y_espacio(tmp_path: Path) -> None:
    """CA3. Con teclado, Intro y Espacio activan el rótulo; solo hay parada en los rótulos
    visibles según la separación mínima ya existente."""
    assert_node_tests_pass("H974 CA3", tmp_path)
    assert_node_tests_pass("H856 CA3", tmp_path)


def test_ca4_el_clic_no_se_cuela_al_mapa(tmp_path: Path) -> None:
    """CA4. El clic en el rótulo no se cuela al mapa de debajo y la zona táctil es cómoda."""
    assert_node_tests_pass("H974 CA4", tmp_path)


def test_ca5_textcontent_y_atenuados_sin_rotulo(tmp_path: Path) -> None:
    """CA5. Los textos siguen entrando con `textContent` y los rótulos de rasgos atenuados siguen
    sin existir."""
    assert_node_tests_pass("H974 CA5", tmp_path)

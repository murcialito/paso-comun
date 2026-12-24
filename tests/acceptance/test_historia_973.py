"""Historia #973: conservar el indicio al cambiar de modo (tests de módulo «H973 CAn»)."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.site.nodo import assert_node_tests_pass

pytestmark = pytest.mark.acceptance


def test_ca1_ruta_elige_la_via_del_indicio(tmp_path: Path) -> None:
    """CA1. Dado un indicio con su ficha abierta, cuando se pasa a modo ruta, entonces la vía
    de ese indicio (`tramo.via`) queda elegida, el indicio sigue seleccionado y el enlace
    lleva `modo=ruta&via=…`."""
    assert_node_tests_pass("H973 CA1", tmp_path)


def test_ca2_indicio_sin_via_no_rompe(tmp_path: Path) -> None:
    """CA2. Dado un indicio sin vía conocida, cuando se pasa a modo ruta, entonces no se
    rompe: se queda el selector sin vía y la ficha se cierra como hoy."""
    assert_node_tests_pass("H973 CA2", tmp_path)


def test_ca3_historia_enciende_la_capa_del_indicio(tmp_path: Path) -> None:
    """CA3. Dado un indicio con su ficha abierta, cuando se pasa a modo historia, entonces se
    enciende la capa de indicios (su ajuste «Indicios a verificar» marcado) y el indicio sigue
    seleccionado."""
    assert_node_tests_pass("H973 CA3", tmp_path)


def test_ca4_sin_indicio_nada_cambia(tmp_path: Path) -> None:
    """CA4. Dado cualquier otro cambio de modo (sin indicio seleccionado), entonces nada
    cambia respecto a hoy."""
    assert_node_tests_pass("H973 CA4", tmp_path)
    assert_node_tests_pass("H865", tmp_path)
    assert_node_tests_pass("H864", tmp_path)

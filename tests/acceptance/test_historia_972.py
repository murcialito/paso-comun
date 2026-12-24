"""Historia #972: «Copiar enlace» con un tramo de otro municipio (tests de módulo «H972 CAn»)."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.site.nodo import assert_node_tests_pass

pytestmark = pytest.mark.acceptance


def test_ca1_enlace_con_municipio_del_tramo_vecino(tmp_path: Path) -> None:
    """CA1. Dado un municipio abierto y un tramo de otro municipio seleccionado, cuando se
    pulsa «Copiar enlace», entonces el enlace lleva el municipio del tramo y su id."""
    assert_node_tests_pass("H972 CA1", tmp_path)


def test_ca2_el_enlace_abre_mismo_municipio_y_tramo(tmp_path: Path) -> None:
    """CA2. Dado ese enlace, cuando se abre en una pestaña nueva, entonces muestra el mismo
    municipio y el mismo tramo con su ficha."""
    assert_node_tests_pass("H972 CA2", tmp_path)


def test_ca3_tramo_propio_sin_regresion(tmp_path: Path) -> None:
    """CA3. Dado un tramo del propio municipio, entonces el enlace sigue siendo el de antes
    (sin regresión en `tests/site/visor.test.mjs` de #185/#407)."""
    assert_node_tests_pass("H407 CA6", tmp_path)
    assert_node_tests_pass("H185 CA4", tmp_path)


def test_ca4_modo_y_via_siguen_en_el_enlace(tmp_path: Path) -> None:
    """CA4. Dado un modo no por defecto o una vía de Ruta, entonces siguen en el enlace como
    hasta ahora."""
    assert_node_tests_pass("H856", tmp_path)
    assert_node_tests_pass("H865", tmp_path)

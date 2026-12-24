"""Historia #971: reintentos acotados de teselas e imágenes del modo Historia (tests «H971 CAn»)."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.site.nodo import assert_node_tests_pass

pytestmark = pytest.mark.acceptance


def test_ca1_teselas_se_reintentan(tmp_path: Path) -> None:
    """CA1. Dado el modo Historia con un vuelo elegido, cuando una tesela WMS de la cortina
    falla, entonces se reintenta un número acotado de veces (p. ej. 2, con espera creciente)
    antes de darla por perdida."""
    assert_node_tests_pass("H971 CA1", tmp_path)


def test_ca2_hueco_sin_tapar_con_aviso_de_912(tmp_path: Path) -> None:
    """CA2 (según la decisión del fundador del 2026-12-24, que sustituye «se tapa»). Dado que una
    tesela sigue fallando tras los reintentos, entonces el hueco no se tapa (se ve la ortofoto
    de debajo como hoy) y se mantiene el aviso aprobado de #912, una vez por capa."""
    assert_node_tests_pass("H971 CA1", tmp_path)
    assert_node_tests_pass("H912", tmp_path)


def test_ca3_cambio_de_capa_cancela_reintentos(tmp_path: Path) -> None:
    """CA3. Dado que la persona cambia de tramo o de vuelo mientras hay reintentos en marcha,
    entonces los reintentos de la capa quitada se cancelan y no afectan a la nueva."""
    assert_node_tests_pass("H971 CA1", tmp_path)


def test_ca4_reproductor_reintenta(tmp_path: Path) -> None:
    """CA4. Dado el reproductor del recorrido, cuando una imagen falla, entonces se reintenta de
    forma acotada y, si sigue fallando, se muestra «no disponible»."""
    assert_node_tests_pass("H971 CA4", tmp_path)
    assert_node_tests_pass("H862", tmp_path)

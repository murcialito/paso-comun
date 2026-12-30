"""Historia #1122: botón en la cabecera del visor para «La historia de la red».

El comportamiento se prueba en `tests/site/visor.test.mjs` (prefijo «H1122 CAn»).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.site.nodo import assert_node_tests_pass

pytestmark = pytest.mark.acceptance

CAPTURAS = Path(__file__).resolve().parents[2] / "docs" / "diseno" / "capturas" / "boton-red-1122"


def test_ca1_tercer_boton_en_la_invitacion(tmp_path: Path) -> None:
    """CA1. La invitación de la cabecera tiene un tercer botón, «La historia de la red» (texto en
    `site/config.js`, en `config.relatos.textos`), con `href="?relato=red"` para que funcione sin
    JavaScript y se pueda abrir en otra pestaña."""
    assert_node_tests_pass("H1122 CA1:", tmp_path)


def test_ca2_abre_el_panel_sin_recargar(tmp_path: Path) -> None:
    """CA2. Con JavaScript, al pulsarlo se abre el panel sin recargar la página y la URL pasa a
    `?relato=red`. Si había una ficha abierta, se sustituye, porque lo ha pedido la persona; la
    regla de no pisar una ficha al cargar desde la URL se mantiene."""
    assert_node_tests_pass("H1122 CA2:", tmp_path, minimum=2)
    assert_node_tests_pass("H1112 CA2:", tmp_path, minimum=2)


def test_ca3_sin_relato_de_la_red_no_se_muestra(tmp_path: Path) -> None:
    """CA3. Si `relatos.json` no está o no trae `red`, el botón no se muestra."""
    assert_node_tests_pass("H1122 CA3:", tmp_path)


def test_ca4_accesible_y_cabe_en_movil(tmp_path: Path) -> None:
    """CA4. Accesible: es un enlace con nombre claro, se usa con teclado y el foco va al panel al
    abrirse. En móvil (375 px) cabe sin romper la cabecera: comprobado con captura."""
    assert_node_tests_pass("H1122 CA4:", tmp_path)
    assert (CAPTURAS / "movil.png").is_file()


def test_ca5_un_test_por_criterio(tmp_path: Path) -> None:
    """CA5. Test de aceptación por criterio en `tests/acceptance/test_historia_<n>.py` y test en
    `visor.test.mjs`."""
    assert_node_tests_pass("H1122 ", tmp_path, minimum=5)

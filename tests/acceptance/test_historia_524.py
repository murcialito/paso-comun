"""Historia #524: la ficha de la vía en el visor muestra tipo, anchura legal, estado jurídico y enlace.

La lógica se prueba con los tests de módulo de `tests/site/visor.test.mjs` (prefijo «H524 CAn»).
La revisión visual del CA6 (móvil y escritorio, con capturas del navegador) es manual: los runners
de los agentes no lanzan un navegador (lección de #85).
"""

# ruff: noqa: E501  (las docstrings copian el criterio literal, que pasa de 100 columnas)

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.site.nodo import SITE, assert_node_tests_pass

pytestmark = pytest.mark.acceptance


def test_ca1_tipo_con_fuente_citada(tmp_path: Path) -> None:
    """CA1. Dada una vía con `divulgacion_tipo`, cuando se abre su ficha, entonces se muestra el texto del tipo con su fuente citada."""
    assert_node_tests_pass("H524 CA1:", tmp_path)


def test_ca2_anchura_legal_con_orden_y_sin_texto_fijo(tmp_path: Path) -> None:
    """CA2. Dada una vía con `anchura_legal`, cuando se abre su ficha, entonces se muestra el texto aprobado (cifra con cita de la orden, variable con mínimo, ambigua con todas las candidatas o «sin dato») y desaparece el texto fijo de anchura anterior."""
    assert_node_tests_pass("H524 CA2:", tmp_path)


def test_ca3_estado_juridico_con_actos_citados(tmp_path: Path) -> None:
    """CA3. Dada una vía con `estado_juridico`, cuando se abre su ficha, entonces se muestra cada estado con su texto y sus actos citados (tipo, fecha, cita, enlace al boletín); sin datos, «Sin datos de estado jurídico»."""
    assert_node_tests_pass("H524 CA3:", tmp_path)


def test_ca4_enlace_a_la_historia_solo_con_ruta_valida(tmp_path: Path) -> None:
    """CA4. Dado `config.paginaHistoria` a `null`, cuando se abre cualquier ficha, entonces no hay enlace; con una ruta válida del propio sitio, entonces hay un enlace accesible y comprobado por el test."""
    assert_node_tests_pass("H524 CA4:", tmp_path)
    config = (SITE / "config.js").read_text(encoding="utf-8")
    assert re.search(r"^  paginaHistoria: null,$", config, re.MULTILINE)


def test_ca5_vias_json_anterior_sin_campos_nuevos(tmp_path: Path) -> None:
    """CA5. Dado un `vias.json` sin alguno de los campos nuevos (versión anterior), cuando se abre la ficha, entonces la ficha sigue como antes y sin errores."""
    assert_node_tests_pass("H524 CA5:", tmp_path)


def test_ca6_accesibilidad_y_sin_desbordes(tmp_path: Path) -> None:
    """CA6. Dada la ficha en móvil y escritorio, entonces el contenido largo no desborda, es accesible con teclado y lector (títulos, `aria`), y se revisa con capturas del navegador."""
    assert_node_tests_pass("H524 CA6:", tmp_path)


def test_ca7_textos_del_dato_o_de_config_sin_terceros(tmp_path: Path) -> None:
    """CA7. Todo texto mostrado sale del dato o de `config.js`; sin titularidad, sin acusaciones, sin llamadas a un modelo, sin recursos de terceros nuevos (CSP intacta)."""
    assert_node_tests_pass("H524 CA7:", tmp_path)
    vista = (SITE / "vista.js").read_text(encoding="utf-8")
    assert "innerHTML" not in vista.replace("innerHTML prohibido", "")
    html = (SITE / "index.html").read_text(encoding="utf-8")
    assert not re.search(r"unsafe-inline|unsafe-eval", html)

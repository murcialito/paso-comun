"""Historia #226: el visor muestra los montes de utilidad pública como capa de contexto.

Un test por criterio. La lógica se prueba en Node (`tests/site/visor.test.mjs`, casos
`H226 CA<n>:`) con la fixture sintética `tests/fixtures/visor/montes/99001.geojson`; aquí van
las comprobaciones estáticas y el lanzamiento de esos casos. Ninguna prueba toca la red.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.site.nodo import ROOT, SITE, assert_node_tests_pass

pytestmark = pytest.mark.acceptance


def _html() -> str:
    return (SITE / "index.html").read_text(encoding="utf-8")


def test_ca1_capa_en_el_panel_apagada_y_carga_solo_lo_visible(tmp_path: Path) -> None:
    """CA1. Dado un índice que incluye la capa `montes_utilidad_publica`, cuando se abre el
    visor, entonces el panel de capas la ofrece, apagada por defecto, y al activarla carga solo
    los ficheros de los municipios visibles (como las demás capas)."""
    casilla = re.search(r'<input[^>]*id="capa-montes_utilidad_publica"[^>]*>', _html())
    assert casilla is not None and "checked" not in casilla.group(0)
    assert "Montes de utilidad pública (catálogo)</span>" in _html()
    assert_node_tests_pass("^H226 CA1:", tmp_path)


def test_ca2_ficha_con_nombre_catalogo_y_atribucion(tmp_path: Path) -> None:
    """CA2. Dado un monte tocado en el mapa, cuando se abre su ficha, entonces muestra el
    nombre, el número de catálogo y la atribución «CC BY 4.0 Comunidad de Madrid», y ningún dato
    de titularidad."""
    assert_node_tests_pass("^H226 CA2:", tmp_path)


def test_ca3_atribucion_en_el_pie_solo_con_la_capa_activa(tmp_path: Path) -> None:
    """CA3. Dada la capa activa, cuando se mira el pie del mapa, entonces aparece su
    atribución; apagada, desaparece."""
    notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
    assert "Atribución declarada por el servicio: `CC BY 4.0 Comunidad de Madrid`" in notice
    assert_node_tests_pass("^H226 CA3:", tmp_path)


def test_ca4_indice_sin_la_capa_no_muestra_el_interruptor(tmp_path: Path) -> None:
    """CA4. Dado un índice sin la capa, cuando se abre el visor, entonces funciona igual y no
    muestra el interruptor."""
    assert_node_tests_pass("^H226 CA4:", tmp_path)


def test_ca5_etiqueta_y_nota_sin_palabras_vetadas(tmp_path: Path) -> None:
    """CA5. Dado `config.js`, cuando un test de lenguaje recorre la etiqueta y la nota de la
    capa, entonces ninguna contiene palabras vetadas (ilegal, usurpación, invasión, robo, etc.)
    ni una afirmación sobre el régimen de paso."""
    assert "Capa de contexto. Consulta la normativa aplicable en cada caso" in _html()
    assert_node_tests_pass("^H226 CA5:", tmp_path)


def test_ca6_estilo_propio_con_relleno_tenue(tmp_path: Path) -> None:
    """CA6. Dada la capa activa, cuando se dibuja, entonces usa relleno tenue y contorno propio,
    distinto de vías pecuarias y de los indicios (test del módulo de estilos)."""
    css = (SITE / "estilo.css").read_text(encoding="utf-8")
    assert ".pc-muestra--monte .l" in css
    assert_node_tests_pass("^H226 CA6:", tmp_path)

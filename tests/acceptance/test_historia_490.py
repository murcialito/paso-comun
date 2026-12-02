"""Historia #490: aviso en la capa «Camino actual» de que no indica que el camino sea público.

Los textos son literales, aprobados por el fundador en la issue el 2026-12-02. Un test los compara
carácter a carácter (CA3); los de comportamiento son los casos `H490` de
`tests/site/visor.test.mjs`.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.site.nodo import SITE, assert_node_tests_pass

pytestmark = pytest.mark.acceptance

NOTA = "Camino sobre el terreno según el IGN. No indica que sea público"
TEXTO_FICHA = (
    "Camino sin asfaltar que existe sobre el terreno según la red de transporte del IGN. "
    "El IGN registra los caminos que se ven, sean públicos o privados: estar en esta capa no "
    "indica que el camino sea público ni que se pueda pasar."
)


def _bloque_camino_actual() -> str:
    config = (SITE / "config.js").read_text(encoding="utf-8")
    inicio = config.index('id: "camino_actual"')
    return config[inicio : config.index("}),", inicio)]


def _cadena(bloque: str, clave: str) -> str:
    encontrado = re.search(rf'{clave}:\s*"([^"]*)"', bloque)
    assert encontrado is not None, f"falta `{clave}` en la capa camino_actual"
    return encontrado.group(1)


def test_ca1_la_capa_muestra_la_nota_aprobada(tmp_path: Path) -> None:
    """CA1. Dada la lista de capas del visor, cuando se ve «Camino actual», entonces muestra la
    `nota` aprobada, igual que las demás capas de contexto."""
    html = (SITE / "index.html").read_text(encoding="utf-8")
    assert f'<span class="pc-capa__desc">{NOTA}</span>' in html
    assert_node_tests_pass("^H490 CA1:", tmp_path)


def test_ca2_la_ficha_incluye_el_texto_aprobado(tmp_path: Path) -> None:
    """CA2. Dado un tramo de «Camino actual», cuando se pulsa, entonces la ficha incluye el
    `textoFicha` aprobado, literal."""
    assert_node_tests_pass("^H490 CA2:", tmp_path)


def test_ca3_los_textos_son_los_aprobados_caracter_a_caracter() -> None:
    """CA3. Los dos textos de la configuración son los aprobados, carácter a carácter."""
    bloque = _bloque_camino_actual()
    assert _cadena(bloque, "nota") == NOTA
    assert _cadena(bloque, "textoFicha") == TEXTO_FICHA

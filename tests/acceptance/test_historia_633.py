"""Historia #633: el visor muestra la capa «Fuentes y puentes (NGBE)» (primera capa de puntos).

Un test por criterio. La lógica se prueba en Node (`tests/site/visor.test.mjs`, casos
`H633 CA<n>:`) con la fixture sintética `tests/fixtures/visor/ngbe/99001.geojson`; aquí van las
comprobaciones estáticas y el lanzamiento de esos casos. Ninguna prueba toca la red.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from parcel_intel.domain.named_place import NAMED_PLACE_ATTRIBUTION, NAMED_PLACE_CARD
from tests.site.nodo import ROOT, SITE, assert_node_tests_pass

pytestmark = pytest.mark.acceptance

FIXTURE = ROOT / "tests" / "fixtures" / "visor" / "ngbe" / "99001.geojson"


def _bloque_capa() -> str:
    config = (SITE / "config.js").read_text(encoding="utf-8")
    inicio = config.index('id: "nomenclator_ngbe"')
    return config[inicio : config.index("orden:", inicio)]


def _literal(clave: str) -> str:
    coincidencia = re.search(rf'\b{clave}:\s*"([^"]*)"', _bloque_capa())
    assert coincidencia is not None, clave
    return coincidencia.group(1)


def test_ca1_puntos_como_circulos_con_estilo_propio(tmp_path: Path) -> None:
    """CA1. Dado el visor con la capa publicada en un municipio del índice, cuando se activa
    «Fuentes y puentes (NGBE)», entonces cada punto se pinta como un círculo (`L.circleMarker`,
    sin icono de imagen) con la clave de estilo propia `nomenclatorNgbe`, de color de contexto
    apagado y distinto de los de los indicios y candidatos, en claro y oscuro. Se ve por encima
    de vías pecuarias y camino actual y por debajo de los indicios, y cambia de radio en `hover`
    y `seleccionado`."""
    mapa = (SITE / "mapa.js").read_text(encoding="utf-8")
    assert "L.circleMarker" in mapa and "pointToLayer" in mapa
    assert 'clave: "nomenclatorNgbe"' in _bloque_capa()
    assert_node_tests_pass("^H633 CA1:", tmp_path, minimum=3)


def test_ca2_ficha_con_rotulo_texto_y_fuente(tmp_path: Path) -> None:
    """CA2. Dado un punto, cuando se pulsa, entonces la ficha muestra el título de la capa, el
    rótulo del subtipo («Fuente», «Manantial», «Pozo» o «Puente», de `rotulosSubtipo`; un subtipo
    ausente o desconocido no muestra rótulo ni el valor crudo), el texto aprobado (`textoFicha`) y
    la fuente con la atribución «Obra derivada de NGBE Continua CC-BY 4.0 ign.es». Ninguna otra
    propiedad del dato se muestra (ni `fecha_dato` ni `id`)."""
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert {f["properties"]["ficha"] for f in fixture["features"]} == {NAMED_PLACE_CARD}
    assert_node_tests_pass("^H633 CA2:", tmp_path)


def test_ca3_apagada_y_oculta_si_ausente(tmp_path: Path) -> None:
    """CA3. Dado el visor recién abierto, cuando se carga un municipio con la capa, entonces
    aparece desactivada. Sin ficheros publicados de la capa en ningún municipio del índice, el
    control no aparece (`ocultarSiAusente`)."""
    html = (SITE / "index.html").read_text(encoding="utf-8")
    casilla = re.search(r'<input[^>]*id="capa-nomenclator_ngbe"[^>]*>', html)
    assert casilla is not None and "checked" not in casilla.group(0)
    assert "Fuentes y puentes (NGBE)</span>" in html
    assert_node_tests_pass("^H633 CA3:", tmp_path)


def test_ca4_textos_literales_y_fuera_del_kit(tmp_path: Path) -> None:
    """CA4. Dado `site/config.js`, cuando se ejecutan los tests, entonces `textoFicha` es igual a
    `NAMED_PLACE_CARD`, la atribución es igual a `NAMED_PLACE_ATTRIBUTION` y a la línea de
    `NOTICE`, y la capa no entra en el kit de campo ni en la exportación GPX (`site/gpx.js`).
    Encuadrar o recorrer no fallan con una capa de puntos: un punto se centra con `setView` y no
    con `fitBounds`, y el modo recorrer la ignora."""
    assert _literal("textoFicha") == NAMED_PLACE_CARD
    assert _literal("atribucion") == NAMED_PLACE_ATTRIBUTION
    notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
    assert f"`{NAMED_PLACE_ATTRIBUTION}`" in notice
    gpx = (SITE / "gpx.js").read_text(encoding="utf-8")
    assert "nomenclator_ngbe" not in gpx
    from parcel_intel.domain.kit_campo import ALLOWED_PROPERTIES

    assert "nomenclator_ngbe" not in {str(k) for k in ALLOWED_PROPERTIES}
    assert "setView" in (SITE / "mapa.js").read_text(encoding="utf-8")
    assert_node_tests_pass("^H633 CA1: hover", tmp_path)

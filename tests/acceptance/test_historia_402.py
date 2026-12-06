"""Historia #402: el visor muestra la capa de contexto «Planeamiento».

Un test por criterio. La lógica se prueba en Node (`tests/site/visor.test.mjs`, casos
`H402 CA<n>:`) con la fixture sintética `tests/fixtures/visor/planeamiento/99001.geojson`; aquí
van las comprobaciones estáticas y el lanzamiento de esos casos. Ninguna prueba toca la red.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from parcel_intel.domain.public_card import BANNED_WORDS
from tests.site.nodo import SITE, assert_node_tests_pass

pytestmark = pytest.mark.acceptance


def _html() -> str:
    return (SITE / "index.html").read_text(encoding="utf-8")


def _bloque_capa() -> str:
    config = (SITE / "config.js").read_text(encoding="utf-8")
    inicio = config.index('id: "planeamiento"')
    return config[inicio : config.index("orden:", inicio)]


def _literal(clave: str) -> str:
    coincidencia = re.search(rf'\b{clave}:\s*"([^"]*)"', _bloque_capa())
    assert coincidencia is not None, clave
    return coincidencia.group(1)


def test_ca1_capa_apagada_con_estilo_propio(tmp_path: Path) -> None:
    """CA1. Dada la capa publicada en #401 y presente en el índice, cuando el visitante abre el
    visor, entonces el panel de capas ofrece «Planeamiento», **apagada** por defecto (sin
    `checked`); al activarla se dibujan los contornos con un estilo neutro, continuo, distinto en
    color y en grosor o patrón del de las demás capas, en claro y en oscuro, y apilado debajo de
    las capas de trazados. `estilo.css` tiene su `.pc-muestra--planeamiento`."""
    casilla = re.search(r'<input[^>]*id="capa-planeamiento"[^>]*>', _html())
    assert casilla is not None and "checked" not in casilla.group(0)
    assert ">Planeamiento</span>" in _html()
    assert ".pc-muestra--planeamiento .l" in (SITE / "estilo.css").read_text(encoding="utf-8")
    assert_node_tests_pass("^H402 CA1:", tmp_path, minimum=2)


def test_ca2_ficha_con_el_texto_oficial(tmp_path: Path) -> None:
    """CA2. Dado un clic en una zona, cuando se abre su ficha, entonces muestra, como texto plano
    (sin `innerHTML`): el texto oficial literal, el instrumento, la fecha del instrumento, la
    fecha de consulta, la fuente y la atribución, y ninguna otra propiedad del dato."""
    assert "innerHTML" not in (SITE / "vista.js").read_text(encoding="utf-8")
    assert_node_tests_pass("^H402 CA2:", tmp_path)


def test_ca3_lenguaje_de_la_capa(tmp_path: Path) -> None:
    """CA3. El rótulo del panel es «Planeamiento»; ningún texto propio del visor para la capa
    contiene «ilegal», «paso», «derecho» ni «corte» ni las palabras de `BANNED_WORDS`. La palabra
    «ilegal» solo puede aparecer dentro del texto oficial literal que viene del dato."""
    li = re.search(r'<li class="pc-capa">\s*<label for="capa-planeamiento".*?</li>', _html(), re.S)
    assert li is not None
    textos = [re.sub(r"<[^>]+>", " ", li.group(0))] + [
        _literal(c) for c in ("titulo", "nota", "nombre", "kitNombre", "fuente", "atribucion")
    ]
    for texto in textos:
        for palabra in ("ilegal", "paso", "derecho", "corte", *BANNED_WORDS):
            assert palabra.lower() not in texto.lower(), (palabra, texto)
    assert_node_tests_pass("^H402 CA3:", tmp_path)


def test_ca4_sin_la_capa_en_el_indice(tmp_path: Path) -> None:
    """CA4. Dado un índice sin `planeamiento` en ningún municipio, cuando se abre el visor,
    entonces no se muestra el interruptor y el visor funciona igual, sin errores."""
    assert_node_tests_pass("^H402 CA4:", tmp_path)


def test_ca5_atribucion_en_el_pie(tmp_path: Path) -> None:
    """CA5. Dada la capa activa, cuando se mira el pie del mapa, entonces aparece la atribución
    de la capa (la de su procedencia, copiada tal cual en `config.js`); apagada, desaparece."""
    sidecars = sorted((SITE / "datos" / "planeamiento").glob("*.procedencia.json"))
    assert sidecars
    for sidecar in sidecars:
        atribucion = json.loads(sidecar.read_text(encoding="utf-8"))["atribucion"]
        assert atribucion == _literal("atribucion")
    assert_node_tests_pass("^H402 CA5:", tmp_path)


def test_ca6_datos_reales_publicados_por_401() -> None:
    """CA6. Dado `site/datos` con los datos reales de #401, cuando el test de #85 lo recorre,
    entonces pasa. Los recuentos de capas y de entradas del panel de `test_historia_85.py` suben
    en uno."""
    ficheros = sorted((SITE / "datos" / "planeamiento").glob("*.geojson"))
    assert ficheros
    campos = {"texto_oficial", "instrumento", "fecha_instrumento", "fecha_consulta"}
    for fichero in ficheros:
        for feature in json.loads(fichero.read_text(encoding="utf-8"))["features"]:
            assert campos <= set(feature["properties"]) <= campos | {"categoria"}


def test_ca7_el_kit_de_campo_no_la_lista(tmp_path: Path) -> None:
    """CA7. Dado el kit de campo en el visor (#223), cuando se muestra, entonces no lista la capa
    de planeamiento."""
    kit = SITE / "datos" / "kit" / "indice.json"
    if kit.exists():
        assert "planeamiento" not in kit.read_text(encoding="utf-8").lower()
    assert_node_tests_pass("^H402 CA7:", tmp_path)

"""Historia #355: el visor muestra la servidumbre aproximada de los cauces (capa de contexto).

Un test por criterio. La lógica se prueba en Node (`tests/site/visor.test.mjs`, casos
`H355 CA<n>:`) con la fixture sintética `tests/fixtures/visor/servidumbre/99001.geojson`; aquí
van las comprobaciones estáticas y el lanzamiento de esos casos. Ninguna prueba toca la red.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from parcel_intel.domain.public_card import BANNED_WORDS
from parcel_intel.domain.watercourse_easement import (
    WATERCOURSE_EASEMENT_ATTRIBUTION,
    WATERCOURSE_EASEMENT_CARD,
)
from tests.site.nodo import ROOT, SITE, assert_node_tests_pass

pytestmark = pytest.mark.acceptance

FIXTURE = ROOT / "tests" / "fixtures" / "visor" / "servidumbre" / "99001.geojson"


def _html() -> str:
    return (SITE / "index.html").read_text(encoding="utf-8")


def _bloque_capa() -> str:
    config = (SITE / "config.js").read_text(encoding="utf-8")
    inicio = config.index('id: "servidumbre_cauces"')
    return config[inicio : config.index("orden:", inicio)]


def _literal(clave: str) -> str:
    coincidencia = re.search(rf'\b{clave}:\s*"([^"]*)"', _bloque_capa())
    assert coincidencia is not None, clave
    return coincidencia.group(1)


def test_ca1_capa_en_el_panel_apagada_y_carga_solo_lo_visible(tmp_path: Path) -> None:
    """CA1. Dado un índice que incluye `servidumbre_cauces`, cuando se abre el visor, entonces el
    panel ofrece «Zona de servidumbre aproximada de los cauces» con la nota «Capa de contexto. Es
    una aproximación, no un deslinde», **apagada** por defecto (sin `checked`), y al activarla
    carga solo los ficheros de los municipios visibles. Sin la capa en ningún municipio del
    índice, no se muestra el interruptor y el visor funciona igual."""
    casilla = re.search(r'<input[^>]*id="capa-servidumbre_cauces"[^>]*>', _html())
    assert casilla is not None and "checked" not in casilla.group(0)
    assert "Zona de servidumbre aproximada de los cauces</span>" in _html()
    assert "Capa de contexto. Es una aproximación, no un deslinde</span>" in _html()
    assert_node_tests_pass("^H355 CA1:", tmp_path)


def test_ca2_ficha_con_el_texto_aprobado(tmp_path: Path) -> None:
    """CA2. Dada una franja tocada en el mapa, cuando se abre su ficha, entonces muestra el
    texto aprobado tal cual (de `config.js` `textoFicha`, igual a `WATERCOURSE_EASEMENT_CARD` y
    al `ficha` de la fixture: lo compara un test), el nombre del cauce si lo hay, la fuente y la
    atribución, y **ninguna** otra propiedad del dato (ni `anchura_usada` ni `ancho_m`). Todo
    como texto plano, sin `innerHTML`."""
    assert _literal("textoFicha") == WATERCOURSE_EASEMENT_CARD
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert {f["properties"]["ficha"] for f in fixture["features"]} == {WATERCOURSE_EASEMENT_CARD}
    assert "innerHTML" not in (SITE / "vista.js").read_text(encoding="utf-8")
    assert_node_tests_pass("^H355 CA2:", tmp_path)


def test_ca3_atribucion_en_el_pie_solo_con_la_capa_activa(tmp_path: Path) -> None:
    """CA3. Dada la capa activa, cuando se mira el pie del mapa, entonces aparece `Obra derivada
    de IGR_HIDROGRAFIA v1 2023 CC-BY 4.0 scne.es`; apagada, desaparece. El literal de
    `config.js` es el de `NOTICE` (`test_historia_85.py` CA4)."""
    assert _literal("atribucion") == WATERCOURSE_EASEMENT_ATTRIBUTION
    notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
    assert f"`{WATERCOURSE_EASEMENT_ATTRIBUTION}`" in notice
    assert_node_tests_pass("^H355 CA3:", tmp_path)


def test_ca4_estilo_propio_de_contexto(tmp_path: Path) -> None:
    """CA4. Dada la capa dibujada, cuando se compara su estilo (`estilos-capas.js`, clave
    `servidumbreCauces`), entonces es continua (sin `dashArray`), con relleno tenue (`RELLENO`
    0,1), el grosor más bajo de todas las capas y un color distinto del de vías pecuarias,
    montes e indicios. Se diferencia de cada una también por grosor o patrón, no solo por color
    (ADR 0046), en claro y en oscuro. Se apila debajo de las demás (`orden` menor que el de
    cualquier otra capa), y `estilo.css` tiene `.pc-muestra--servidumbre .l`."""
    css = (SITE / "estilo.css").read_text(encoding="utf-8")
    assert ".pc-muestra--servidumbre .l" in css
    assert_node_tests_pass("^H355 CA4:", tmp_path)


def test_ca5_lenguaje_de_la_capa(tmp_path: Path) -> None:
    """CA5. Dado `config.js` e `index.html`, cuando un test de lenguaje recorre todos los textos
    de la capa (`titulo`, `nota`, `nombre`, `kitNombre`, `fuente`, `atribucion`, `textoFicha` y
    el texto del `<li>` del panel), entonces ninguno contiene «paso», «derecho» ni «corte» (sin
    distinguir mayúsculas), ni las palabras vetadas de `BANNED_WORDS`."""
    li = re.search(
        r'<li class="pc-capa">\s*<label for="capa-servidumbre_cauces".*?</li>', _html(), re.S
    )
    assert li is not None
    texto_li = re.sub(r"<[^>]+>", " ", li.group(0))
    textos = [texto_li] + [
        _literal(c)
        for c in ("titulo", "nota", "nombre", "kitNombre", "fuente", "atribucion", "textoFicha")
    ]
    for texto in textos:
        for palabra in ("paso", "derecho", "corte", *BANNED_WORDS):
            assert palabra.lower() not in texto.lower(), (palabra, texto)
    assert_node_tests_pass("^H355 CA5:", tmp_path)


def test_ca6_datos_reales_publicados_por_354() -> None:
    """CA6. Dados los datos reales que publicó #354 en `site/datos/servidumbre_cauces/`, cuando
    el test de #85 recorre `site/datos`, entonces pasa. Los recuentos de capas y de entradas del
    panel de `test_historia_85.py` suben en uno, sin relajar nada más, y los tests de #226
    siguen en verde sin cambios."""
    datos = SITE / "datos" / "servidumbre_cauces"
    ficheros = sorted(datos.glob("*.geojson"))
    assert ficheros
    for fichero in ficheros:
        assert (datos / f"{fichero.name}.procedencia.json").is_file()
        for feature in json.loads(fichero.read_text(encoding="utf-8"))["features"]:
            assert set(feature["properties"]) <= {"nombre", "anchura_usada", "ancho_m", "ficha"}
            assert feature["properties"]["ficha"] == WATERCOURSE_EASEMENT_CARD


def test_ca7_el_kit_de_campo_no_la_lista(tmp_path: Path) -> None:
    """CA7. Dado el kit de campo en el visor (#223), cuando se muestra, entonces no lista la capa
    de servidumbre (el índice del kit no la nombra)."""
    kit = SITE / "datos" / "kit" / "indice.json"
    if kit.exists():
        assert "servidumbre" not in kit.read_text(encoding="utf-8")
    assert_node_tests_pass("^H355 CA7:", tmp_path)

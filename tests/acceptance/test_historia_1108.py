"""Historia #1108: el visor abre en conocer y recorrer; el estado de los caminos es una capa que se
enciende (hija A de #1107, enmienda del ADR 0154).

Los criterios de comportamiento se ejercitan en `tests/site/visor.test.mjs` («H1108 CAn»); aquí van,
además, las comprobaciones estáticas de `site/`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE
from tests.site.nodo import assert_node_tests_pass

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
CAPTURAS = RAIZ / "docs" / "diseno" / "capturas" / "conocer-1108"
ADR = next((RAIZ / "docs" / "adr").glob("0154-*.md"))


def _texto(ruta: str) -> str:
    return (SITE / ruta).read_text(encoding="utf-8")


def _visible(html: str) -> str:
    sin = re.sub(r"<(script|style|svg)\b.*?</\1>|<!--.*?-->", " ", html, flags=re.DOTALL)
    return " ".join(re.sub(r"<[^>]+>", " ", sin).split())


def test_ca1_capas_apagadas_por_defecto(tmp_path: Path) -> None:
    """CA1. Dado un enlace sin estado, cuando se abre el visor (España o municipio, en cualquier
    modo), entonces se ven vías pecuarias y camino actual, y `discrepancias`, `candidatos` y
    `discrepancias_informativas` nacen apagadas."""
    assert_node_tests_pass("^H1108 CA1", tmp_path)
    html = _texto("index.html")
    for capa in ("discrepancias", "candidatos", "discrepancias_informativas"):
        casilla = re.search(rf'<input[^>]*id="capa-{capa}"[^>]*>', html)
        assert casilla is not None and "checked" not in casilla.group(0), capa


def test_ca2_un_control_estado_de_los_caminos(tmp_path: Path) -> None:
    """CA2. Dado cualquier modo que ofrece esas capas, entonces un único control llamado «Estado de
    los caminos» las enciende y apaga (`discrepancias` y `candidatos`), con teclado y en móvil. Un
    enlace a un tramo o indicio sigue encendiendo su capa, como hoy. En Ruta, la cinta muestra los
    tramos solo con el control encendido y sin él no sugiere que no haya ninguno."""
    assert_node_tests_pass("^H1108 CA2", tmp_path, minimum=3)
    # Teclado: el control es un botón nativo con rol de interruptor.
    vista = _texto("vista.js")
    assert 'boton.setAttribute("role", "switch")' in vista


def test_ca3_color_neutro(tmp_path: Path) -> None:
    """CA3. Dado el control encendido, entonces esas capas se dibujan en un color neutro, sin rojo,
    bermellón, naranja ni ámbar, en tema claro y oscuro y también en leyenda, muestras y rótulos
    (test de tono). Siguen distinguiéndose de las vías y del camino por patrón, no solo por color,
    y se leen sobre mapa y ortofoto con contraste AA."""
    assert_node_tests_pass("^H1108 CA3", tmp_path)
    tokens = _texto("css/tokens.css")
    colores = re.findall(
        r"--capa-(?:hilo-)?(?:indicio|candidato)(?:-halo)?:\s*(#[0-9a-f]{6})", tokens
    )
    assert colores
    for color in colores:
        canales = [int(color[i : i + 2], 16) for i in (1, 3, 5)]
        assert max(canales) - min(canales) <= 25, color


def test_ca4_portada(tmp_path: Path) -> None:
    """CA4. Dada la primera pantalla, entonces lema, título, `meta` descripción, Open Graph y
    JSON-LD hablan de conocer, recorrer y cuidar los caminos, y hay una entrada visible a recorrer
    una vía y a «Las vías, una a una», sin tapar el mapa en 390 px."""
    html = _texto("index.html")
    cabecera = re.search(r"<header.*?</header>", html, re.DOTALL)
    assert cabecera is not None
    bloques = [
        _visible(cabecera.group(0)),
        re.search(r"<title>(.*?)</title>", html).group(1),  # type: ignore[union-attr]
        *re.findall(
            r'<meta (?:name="description"|property="og:(?:title|description)") content="([^"]*)"',
            html,
        ),
        *(
            n["description"]
            for n in json.loads(
                re.search(
                    r'<script type="application/ld\+json">(.*?)</script>', html, re.DOTALL
                ).group(1)  # type: ignore[union-attr]
            )["@graph"]
        ),
    ]
    assert len(bloques) == 7
    for bloque in bloques:
        minusculas = bloque.lower()
        assert all(raiz in minusculas for raiz in ("conoce", "recorr", "cuida")), bloque
    # #1126 (ADR 0181): la entrada a recorrer una vía es la pestaña Recorre y «Las vías, una a una»
    # pasa de la cabecera a la tarjeta de Conoce, que se ve en la primera pantalla (en móvil, en el
    # dock, sin tapar el mapa).
    assert re.search(r'id: "recorre",\s*nombre: "Recorre"', _texto("modos.js"))
    conoce = re.search(
        r'<section class="pc-conoce" id="conoce"[^>]*>.*?</section>', html, re.DOTALL
    )
    assert conoce is not None
    # #1132 (ADR 0182): «Las vías, una a una» pasa a «Las vías», en `/vias/`.
    assert 'href="vias/"' in conoce.group(0)
    assert ">Las vías</a>" in conoce.group(0)
    css = _texto("estilo.css")
    # En móvil el lema se pliega fuera de la primera pantalla.
    assert 'body[data-ambito="municipio"] .pc-lema' in css


def test_ca5_nombres_sin_indicio(tmp_path: Path) -> None:
    """CA5. Dados los nombres visibles de capas, controles, rótulos, leyenda y título de ficha,
    entonces no usan «indicio», «candidato» ni «corte» como etiqueta: hablan de tramos «por
    comprobar». La ficha de un tramo conserva que no es un dictamen, la confianza en palabras y la
    evidencia con fuente y fecha."""
    assert_node_tests_pass("^H1108 CA5", tmp_path)
    html = _texto("index.html")
    etiquetas = re.findall(r'class="pc-capa__(?:nombre|desc)">([^<]*)<|<legend>([^<]*)<', html)
    for nombre, leyenda in etiquetas:
        texto = nombre or leyenda
        if texto.startswith("Tramos revisados por una persona"):
            continue  # nota larga validada (#825), no es una etiqueta
        assert not re.search(r"indicio|candidato|\bcortes?\b", texto, re.IGNORECASE), texto
    assert_node_tests_pass("^H95 CA(4|5|6)", tmp_path)


def test_ca6_invitacion(tmp_path: Path) -> None:
    """CA6. Dada la ficha de una vía o de un tramo, entonces hay una invitación «¿Has pasado por
    aquí? Cuéntanos cómo está». Con avisos apagados lleva a `contacto/` (sin formulario ni datos
    nuevos); con `AVISOS_ABIERTOS` encendido abre el formulario existente. No promete publicar lo
    enviado."""
    assert_node_tests_pass("^H1108 CA6", tmp_path)
    assert (SITE / "contacto" / "index.html").is_file()
    assert "AVISOS_ABIERTOS = false" in _texto("config.js")


def test_ca7_aviso_permanente_y_lenguaje() -> None:
    """CA7. Dado cualquier estado del visor, entonces sigue visible un aviso permanente en una
    frase: cartografía informativa, no deslinde; lo que está por comprobar no es un dictamen.
    Atribuciones visibles, ninguna `BANNED_WORDS`, ni propietarios ni referencias catastrales."""
    html = _texto("index.html")
    aviso = re.search(r'<div class="pc-avisos".*?</div>', html, re.DOTALL)
    assert aviso is not None and aviso.group(0).count("<p") == 1
    assert _visible(aviso.group(0)) == (
        "Cartografía informativa, no es un deslinde; lo que está por comprobar no es un dictamen."
    )
    visible = _visible(html).replace("No muestra datos de propietarios", "")
    assert not banned_words_in(visible), banned_words_in(visible)
    assert CADASTRAL_REFERENCE_RE.search(html) is None
    for ident in ("panel-atribucion", "ficha-atribucion"):
        assert f'id="{ident}"' in html


def test_grosor_segun_el_zoom(tmp_path: Path) -> None:
    """Enmienda del fundador en la PR: trazo más fino de lejos que de cerca y toque ancho."""
    assert_node_tests_pass("H1108 ZOOM:", tmp_path, minimum=2)
    assert "dianaPulsables: true" in _texto("app.js")


@pytest.mark.integration
def test_ca8_enmienda_y_capturas() -> None:
    """CA8. Dado el ADR 0154, entonces una enmienda recoge capas por defecto, control y color;
    capturas de escritorio y móvil, claro y oscuro, en `docs/diseno/capturas/`, con `errores.txt`
    vacío. [integración: navegador]"""
    enmienda = ADR.read_text(encoding="utf-8").split("historia #1108")[1]
    for frase in ("Capas por defecto", "Un solo control", "Color neutro"):
        assert frase in enmienda, frase
    nombres = [p.name for p in CAPTURAS.glob("*.png")]
    for pantalla in ("escritorio", "movil"):
        for tema in ("claro", "oscuro"):
            assert any(pantalla in n and tema in n for n in nombres), (pantalla, tema)
    assert all(p.stat().st_size < 400_000 for p in CAPTURAS.glob("*.png"))
    assert (CAPTURAS / "errores.txt").read_text(encoding="utf-8").strip() == ""

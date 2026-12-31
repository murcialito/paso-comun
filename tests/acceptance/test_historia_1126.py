"""Historia #1126: pestañas Conoce, Recorre y Cuida, y comparación de vuelos desde la ficha del
tramo (ADR 0181, épica #1136). Los criterios de comportamiento se ejercitan en
`tests/site/visor.test.mjs` («H1126 CAn» y los tests de historias anteriores reescritos sobre la
tabla nueva); aquí van, además, las comprobaciones estáticas de `site/` y las capturas de
`docs/diseno/capturas/pestanas-1126/`."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE
from tests.acceptance.test_historia_1125 import VETADO
from tests.site.nodo import assert_node_tests_pass

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
CAPTURAS = RAIZ / "docs" / "diseno" / "capturas" / "pestanas-1126"


def _texto(ruta: str) -> str:
    return (SITE / ruta).read_text(encoding="utf-8")


def _visible(html: str) -> str:
    sin = re.sub(r"<(script|style|svg)\b.*?</\1>|<!--.*?-->", " ", html, flags=re.DOTALL)
    return " ".join(re.sub(r"<[^>]+>", " ", sin).split())


def _cabecera(html: str) -> str:
    inicio = html.index('<header class="pc-barra cabecera">')
    return html[inicio : html.index("</header>", inicio)]


def test_ca1_tres_pestanas_conoce_activa(tmp_path: Path) -> None:
    """CA1. Dado el visor sin parámetros, cuando carga, entonces la barra tiene exactamente Conoce,
    Recorre y Cuida, en ese orden, con Conoce activa, y ningún control visible se llama
    «Caminos», «Ruta», «Historia» ni «Recorrer»."""
    assert_node_tests_pass("^H1126 CA1:", tmp_path)
    modos = _texto("modos.js")
    assert re.findall(r'id: "(\w+)",[^\n]*\n\s*nombre: "(\w+)"', modos) == [
        ("conoce", "Conoce"),
        ("recorre", "Recorre"),
        ("cuida", "Cuida"),
    ]
    assert 'MODO_POR_DEFECTO = "conoce"' in modos
    html = _texto("index.html")
    controles = re.findall(r"<(button|a)\b[^>]*>(.*?)</\1>", html, flags=re.DOTALL)
    nombres = {" ".join(re.sub(r"<[^>]+>", " ", t).split()) for _, t in controles}
    assert nombres.isdisjoint({"Caminos", "Ruta", "Historia", "Recorrer"}), nombres


def test_ca2_conoce_con_su_tarjeta_y_cabecera_sin_invitaciones(tmp_path: Path) -> None:
    """CA2. Dado Conoce, entonces se ven las vías pecuarias y el camino actual, el estado de los
    caminos está apagado, y «Las vías, una a una» y «La historia de la red» (esta solo con su
    relato disponible, como hoy) se ofrecen dentro de Conoce. La cabecera ya no tiene botones de
    invitación: no existe «Recorre una vía»."""
    assert_node_tests_pass("^H1126 CA2:", tmp_path)
    html = _texto("index.html")
    tarjeta = re.search(
        r'<section class="pc-conoce" id="conoce"[^>]*>.*?</section>', html, re.DOTALL
    )
    assert tarjeta is not None
    # #1132 (ADR 0182): «Las vías, una a una» pasa a «Las vías», en `/vias/`.
    assert '<a class="pc-conoce__enlace" href="vias/">Las vías</a>' in tarjeta.group(0)
    assert 'id="historia-red" href="?relato=red"' in tarjeta.group(0)
    assert "pc-invitacion" not in html and "recorrer-una-via" not in html
    assert "Recorre una vía" not in _visible(html)
    assert "pc-invitacion" not in _texto("estilo.css")
    assert "historia-red" not in _cabecera(html)


def test_ca3_recorre_con_cinta_y_seguimiento(tmp_path: Path) -> None:
    """CA3. Dado Recorre, entonces están la tarjeta de vía con su cinta y el botón de seguimiento
    por GPS (renombrado para que no se confunda con la pestaña, p. ej. «Seguir mi posición») con
    su «Aviso de respeto». En Conoce y Cuida esos dos botones no se muestran, salvo que el
    seguimiento esté activo: entonces se puede parar desde cualquier pestaña. El estado de los
    caminos sigue apagado al entrar."""
    assert_node_tests_pass("^H1126 CA3:", tmp_path)
    css = _texto("estilo.css")
    assert (
        'body:not([data-modo="recorre"]):not([data-recorrer="activo"]) .pc-recorrer '
        "{ display: none; }" in css
    )
    html = _texto("index.html")
    assert re.search(r'id="recorrer-boton"[^>]*>[^<]*Seguir mi posición', html) or (
        "Seguir mi posición" in html
    )
    assert "Aviso de respeto" in html


def test_ca4_cuida_enciende_los_tramos(tmp_path: Path) -> None:
    """CA4. Dado Cuida, cuando la persona la elige, entonces se encienden las capas de tramos por
    comprobar (la automática y la revisada a mano) con la confianza en leyenda y rótulos; al
    volver a Conoce o Recorre se apagan, salvo que haya abierta la ficha de un tramo (se
    conserva, como en #973). El estado de los caminos solo se enciende por acción de la persona o
    por un enlace."""
    assert_node_tests_pass("^H1126 CA4:", tmp_path)
    assert_node_tests_pass("^H973 CA[13]:", tmp_path, minimum=2)
    # Al cargar (Conoce) siguen apagadas: las casillas del panel no nacen marcadas.
    html = _texto("index.html")
    for capa in ("discrepancias", "candidatos"):
        casilla = re.search(rf'<input[^>]*id="capa-{capa}"[^>]*>', html)
        assert casilla is not None and "checked" not in casilla.group(0), capa


def test_ca5_comparacion_desde_la_ficha(tmp_path: Path) -> None:
    """CA5. Dado un tramo con tabla de vuelos, cuando se abre su ficha, entonces desde ella se puede
    comparar con la ortofoto actual (la cortina) y reproducir el recorrido, sin dos controles con
    el mismo nombre. Al cerrar la comparación o la ficha se quita la cortina y vuelven el fondo y
    la paleta anteriores. Sin tabla de vuelos o sin las marcas de validación, no hay control. No
    queda ningún «Elige un tramo»."""
    assert_node_tests_pass("^H1126 CA5:", tmp_path)
    assert_node_tests_pass("^H864 CA[4679]:", tmp_path, minimum=4)
    html = _texto("index.html")
    ficha = html[html.index('id="ficha"') : html.index('id="ficha-cuerpo"')]
    assert 'id="historia"' in ficha, "la tarjeta de la comparación vive en la ficha"
    for ruta in ("index.html", "config.js", "vista-cortina.js", "cortina.js"):
        assert "Elige un tramo" not in _texto(ruta), ruta


def test_ca6_comparacion_en_movil() -> None:
    """CA6. Dado el visor en 375×812 con la comparación abierta, entonces el mapa, el selector de
    vuelo y el control de la cortina se ven y se usan a la vez, y la atribución del vuelo está
    presente."""
    css = _texto("estilo.css")
    movil = css[css.index("@media (max-width: 899px)") :]
    assert re.search(
        r'body\[data-comparacion="abierta"\] \.pc-ficha__cuerpo[^{]*\{[^}]*display: none', movil
    )
    assert re.search(
        r'body\[data-comparacion="abierta"\] \.pc-ficha \{[^}]*max-height: none', movil
    )
    # La atribución del vuelo entra con la cortina (ADR 0161) y su entidad, en la línea compacta.
    controlador = _texto("controlador.js")
    assert "estado.cortina?.atribucion" in controlador
    # Revisión de #1126: la entidad sale de la atribución del vuelo (1956-1957: Ejército de Tierra).
    assert "entidadDelVuelo(config, estado.cortina.atribucion)" in controlador
    config = _texto("config.js")
    assert 'dominio: "ejercito.defensa.gob.es", entidad: "Ejército de Tierra"' in config
    assert (CAPTURAS / "comparacion-movil-claro.png").is_file()


def test_ca7_enlaces_antiguos(tmp_path: Path) -> None:
    """CA7. Enlaces antiguos. Cada uno abre lo que prometía y se reescribe en la forma nueva: sin
    `modo`, `modo=caminos`, `modo=evidencia` o desconocido: Conoce, sin `modo`; `modo=ruta` (con
    o sin `via`): Recorre con la misma vía; `modo=historia` con `tramo` (con o sin `vuelo`):
    Cuida, ficha del tramo y comparación abierta en ese vuelo; `modo=historia` sin `tramo`:
    Conoce en el mismo municipio; `tramo=` de un indicio o tramo sin `modo`: Cuida, su capa
    encendida y su ficha abierta; un `tramo=` de vía pecuaria se queda en Conoce; `historia=1` y
    `relato=red` siguen funcionando."""
    assert_node_tests_pass("^H1126 CA7:", tmp_path, minimum=2)
    assert_node_tests_pass("^H980 CA2:", tmp_path)
    assert "controlador.iniciar(normalizarEnlace(leerEnlace(location.search)))" in _texto("app.js")


def test_ca8_un_solo_aviso_global() -> None:
    """CA8. Dado cualquier estado del visor, en 375×812 y en escritorio, entonces hay un solo aviso
    visible y recoge las dos ideas: cartografía informativa que no es un deslinde, y lo que está
    por comprobar no es un dictamen. También con ficha, comparación y reproductor abiertos."""
    html = _texto("index.html")
    avisos = re.findall(r'<p class="pc-aviso"[^>]*>(.*?)</p>', html, flags=re.DOTALL)
    assert len(avisos) == 1, avisos
    texto = " ".join(re.sub(r"<[^>]+>", " ", avisos[0]).split())
    assert "no es un deslinde" in texto and "no es un dictamen" in texto
    bloque = re.search(r'<div class="pc-avisos"[^>]*>', html)
    assert bloque is not None and "hidden" not in bloque.group(0)
    css = _texto("estilo.css")
    assert not re.search(r"\.pc-avisos[^{,]*\{[^}]*display: none", css)
    assert re.search(
        r'body\[data-recorrido="abierto"\] \.pc-avisos \{ z-index: calc\(var\(--z-modal\) \+ 1\)',
        css,
    )
    assert not re.search(r'data-comparacion="abierta"\][^{]*\.pc-avisos', css), (
        "no se mueve con la comparación"
    )
    info = (CAPTURAS / "errores.txt").read_text(encoding="utf-8")
    assert info.strip() == ""


def test_ca9_atribucion_compacta(tmp_path: Path) -> None:
    """CA9. Dado el visor en 375×812, entonces la atribución ocupa una línea que nombra a todos los
    entidades de las capas visibles y del fondo, con un control «Fuentes» (usable con teclado,
    con `aria-expanded`) que despliega el texto íntegro y literal de cada atribución. En
    escritorio se ve íntegra como hoy."""
    assert_node_tests_pass("^H1126 CA9:", tmp_path, minimum=2)
    assert_node_tests_pass("^H185 CA5:", tmp_path)
    mapa = _texto("mapa.js")
    assert 'L.DomUtil.create("span", "pc-atrib-entidades", div)' in mapa
    assert "botonFuentes.ponerEntidades" in mapa or "ponerEntidades(entidades)" in mapa
    css = _texto("estilo.css")
    assert ".pc-atrib-control { display: none; }" in css, "en escritorio, la atribución íntegra"


def test_ca10_portada_movil_sin_controles_sueltos() -> None:
    """CA10. Dado 375×812 en la portada, entonces antes del mapa no hay más controles que buscador,
    menú y las tres pestañas (con los ajustes de la pestaña activa), sin controles flotantes
    sueltos que tapen la cabecera ni desplazamiento horizontal."""
    html = _texto("index.html")
    cabecera = _cabecera(html)
    botones = re.findall(r"<(?:button|a|input)\b[^>]*>", cabecera)
    ids = [re.search(r'id="([^"]+)"', b).group(1) for b in botones if 'id="' in b]  # type: ignore[union-attr]
    # El buscador, el menú (un `details` con enlaces sin id) y los borradores de aviso (oculto salvo
    # que haya alguno guardado, #869).
    assert set(ids) == {"buscar", "borradores-control"}, ids
    assert 'id="borradores-control"' in cabecera and re.search(
        r'id="borradores-control"[^>]*hidden', cabecera
    )
    assert '<details class="pc-menu" id="menu">' in cabecera
    css = _texto("estilo.css")
    # El GPS y su aviso no flotan en la portada (Conoce).
    assert 'body:not([data-modo="recorre"]):not([data-recorrer="activo"]) .pc-recorrer' in css
    for nombre in ("conoce-portada-movil-claro.png", "conoce-portada-movil-oscuro.png"):
        assert (CAPTURAS / nombre).is_file(), nombre


def test_ca11_teclado_anuncios_y_textos(tmp_path: Path) -> None:
    """CA11. Las pestañas se usan con teclado, anuncian la activa y el cambio de modo, y los textos
    públicos nuevos o cambiados pasan la lista de palabras vetadas y la de #1125, con sus marcas
    de validación renovadas cuando las tengan."""
    assert_node_tests_pass("^H1126 CA11:", tmp_path)
    html = _texto("index.html")
    assert re.search(
        r'role="toolbar"[^>]*aria-label="Pestañas del mapa"'
        r'|aria-label="Pestañas del mapa"[^>]*role="toolbar"',
        html,
    )
    config = _texto("config.js")
    marca = re.search(
        r"HISTORIA_TEXTOS_VALIDACION = Object\.freeze\(\{(.*?)\}\);", config, re.DOTALL
    )
    assert marca is not None and "#1126" in marca.group(1)
    nuevos = [
        "Conoce", "Recorre", "Cuida", "Pestañas del mapa", "Ajustes de la pestaña",
        "Seguir mi posición", "Dejar de seguir", "Ver vuelo a vuelo", "Cerrar la comparación",
        "No hay vuelos antiguos del IGN para comparar aquí. Puedes verlos vuelo a vuelo.",
        "Para saber más", "Fuentes",
    ]  # fmt: skip
    for texto in nuevos:
        assert texto in config or texto in html or texto in _texto("modos.js"), texto
        assert banned_words_in(texto) == (), texto
        assert not VETADO.search(texto), texto
        assert not CADASTRAL_REFERENCE_RE.search(texto), texto


def test_ca12_cambio_de_pestana_con_la_comparacion(tmp_path: Path) -> None:
    """CA12 (arquitecto). Dada la comparación abierta, cuando la persona cambia de pestaña, entonces
    la comparación se cierra (sin cortina ni `vuelo=` en el enlace) y se aplican el fondo y la
    paleta de la pestaña nueva, mientras la ficha del tramo sigue abierta (#973). Mientras la
    comparación está abierta, el ajuste de fondo no cambia la base (la derecha de la cortina es
    la ortofoto actual)."""
    assert_node_tests_pass("^H1126 CA12:", tmp_path)
    css = _texto("estilo.css")
    assert re.search(r'body\[data-comparacion="abierta"\] fieldset\.pc-fondo', css)


def test_ca13_vuelo_del_enlace_tras_la_carga(tmp_path: Path) -> None:
    """CA13 (arquitecto, lección de #864). Dado un enlace en la forma nueva
    `?municipio=<ine>&tramo=<id>&modo=cuida&vuelo=<periodo>` con el fichero de tramos aún
    cargando, cuando termina de cargar, entonces la comparación se abre en ese vuelo (no en el
    más antiguo); un periodo que no está en la tabla ya cargada se ignora y el enlace se
    reescribe sin él. Un `vuelo=` sin `tramo` se ignora."""
    assert_node_tests_pass("^H1126 CA13:", tmp_path)
    assert_node_tests_pass("^H864 CA8:", tmp_path)


def test_capturas_y_adr() -> None:
    """Diseño, ADR y capturas finales (escritorio y móvil, claro y oscuro; como mucho 8 PNG de menos
    de 400 KB) con `errores.txt` vacío."""
    pngs = sorted(CAPTURAS.glob("*.png"))
    assert 4 <= len(pngs) <= 8
    assert all(p.stat().st_size < 400_000 for p in pngs)
    nombres = " ".join(p.name for p in pngs)
    for parte in ("escritorio", "movil", "claro", "oscuro"):
        assert parte in nombres, parte
    adr = next((RAIZ / "docs" / "adr").glob("0181-*.md")).read_text(encoding="utf-8")
    assert "Conoce, Recorre y Cuida" in adr
    diseno = (RAIZ / "docs" / "diseno" / "pestanas-visor.md").read_text(encoding="utf-8")
    assert "capturas/pestanas-1126/" in diseno

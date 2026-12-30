"""Historia #856: el visor se organiza por modos (barra de modos y modo Caminos, ADR 0154).

Visor: tests de módulo de `tests/site/visor.test.mjs` con el prefijo «H856 CAn» (controlador con la
tabla `MODOS` inyectada, vista con un documento falso, `mapa.js` con el Leaflet falso), más
comprobaciones estáticas de `site/index.html`, `site/estilo.css` y `site/modos.js`.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from parcel_intel.domain.public_card import BANNED_WORDS
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE
from tests.acceptance.test_historia_166 import _declaraciones_de
from tests.site.nodo import assert_node_tests_pass

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
INDEX = SITE / "index.html"
ESTILO = SITE / "estilo.css"
CAPTURAS = RAIZ / "docs" / "diseno" / "capturas" / "modos-856"
CONTEXTO = ("montes_utilidad_publica", "servidumbre_cauces", "planeamiento", "nomenclator_ngbe")


class _Nodo:
    def __init__(self, tag: str, attrs: dict[str, str], padre: _Nodo | None) -> None:
        self.tag, self.attrs, self.padre = tag, attrs, padre
        self.hijos: list[_Nodo] = []

    def ancestros(self) -> list[_Nodo]:
        lista, nodo = [], self.padre
        while nodo is not None:
            lista.append(nodo)
            nodo = nodo.padre
        return lista

    def descendientes(self) -> list[_Nodo]:
        return [d for h in self.hijos for d in (h, *h.descendientes())]


class _Arbol(HTMLParser):
    VACIOS = {"meta", "link", "input", "br", "img", "source", "line", "circle", "path"}

    def __init__(self) -> None:
        super().__init__()
        self.raiz = _Nodo("#", {}, None)
        self.actual = self.raiz

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        nodo = _Nodo(tag, {k: v or "" for k, v in attrs}, self.actual)
        self.actual.hijos.append(nodo)
        if tag not in self.VACIOS:
            self.actual = nodo

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.actual.hijos.append(_Nodo(tag, {k: v or "" for k, v in attrs}, self.actual))

    def handle_endtag(self, tag: str) -> None:
        nodo: _Nodo | None = self.actual
        while nodo is not None and nodo.tag != tag:
            nodo = nodo.padre
        if nodo is not None and nodo.padre is not None:
            self.actual = nodo.padre


def _arbol() -> _Nodo:
    parser = _Arbol()
    parser.feed(INDEX.read_text(encoding="utf-8"))
    return parser.raiz


def _por_id(raiz: _Nodo, ident: str) -> _Nodo:
    for nodo in raiz.descendientes():
        if nodo.attrs.get("id") == ident:
            return nodo
    raise AssertionError(f"falta #{ident}")


def _px(valor: str) -> float:
    return 44.0 if valor == "var(--tap)" else float(valor.removesuffix("px"))


def _movil(css: str) -> str:
    """Las reglas del primer bloque `@media (max-width: 899px)`."""
    inicio = css.index("@media (max-width: 899px) {")
    profundidad, i = 0, css.index("{", inicio)
    for j in range(i, len(css)):
        profundidad += {"{": 1, "}": -1}.get(css[j], 0)
        if profundidad == 0:
            return css[i + 1 : j]
    raise AssertionError("bloque móvil sin cerrar")


def test_ca1_barra_de_modos_con_botones_pulsables_y_sin_interruptores_a_la_vista(
    tmp_path: Path,
) -> None:
    """CA1. Dado el visor abierto en móvil (375 px) sin enlace, cuando carga, entonces el modo
    activo es Caminos, hay una barra inferior de modos al alcance del pulgar (cada botón de al menos
    44 × 44 px, `aria-pressed` o rol `tablist`/`tab` con el seleccionado indicado) y la lista de
    nueve interruptores no se ve."""
    assert_node_tests_pass("H856 CA1:", tmp_path)
    raiz = _arbol()
    barra = _por_id(raiz, "modos")
    assert (
        barra.attrs.get("role") == "toolbar"
        and barra.attrs.get("aria-label") == "Pestañas del mapa"  # #1126: los modos son pestañas
    )
    boton = _declaraciones_de(".pc-modos__boton")
    assert _px(boton["min-height"]) >= 44 and _px(boton["min-width"]) >= 44
    css = ESTILO.read_text(encoding="utf-8")
    movil = _movil(css)
    # En móvil el dock va abajo, con la barra de modos en su borde inferior (column-reverse).
    dock = re.search(r"\.pc-dock \{([^}]*)\}", movil)
    assert dock and "bottom: 0" in dock.group(1) and "column-reverse" in dock.group(1)
    # Plegada, la hoja de capas (y con ella los nueve interruptores) no se ve.
    assert re.search(
        r'body:not\(\[data-panel="abierto"\]\) \.pc-cuerpo \{ display: none; \}', movil
    )


def test_ca2_caminos_enciende_vias_camino_e_indicios_y_el_mapa_ocupa_la_pantalla(
    tmp_path: Path,
) -> None:
    """CA2. Dado el modo Caminos, cuando se muestra, entonces están encendidas las vías pecuarias,
    el camino actual y los indicios (`discrepancias` y `candidatos`); el resto de capas, apagadas; y
    el mapa ocupa la pantalla salvo la barra de modos, la fila de ajustes y la tarjeta mínima (sin
    panel de capas desplegado)."""
    assert_node_tests_pass("H856 CA2:", tmp_path)
    modos = (SITE / "modos.js").read_text(encoding="utf-8")
    assert '["vias_pecuarias", "camino_actual", "discrepancias", "candidatos"]' in modos
    # #1108: el modo las ofrece, pero nacen apagadas hasta encender «Estado de los caminos».
    assert 'apagadas: Object.freeze(["discrepancias", "candidatos"])' in modos
    # El HTML sigue con los indicios sin `checked` (#95, #171): lo que los enciende es el modo.
    html = INDEX.read_text(encoding="utf-8")
    for ident in ("discrepancias", "candidatos", *CONTEXTO):
        assert re.search(rf'id="capa-{ident}" name="{ident}">', html), ident
    # El mapa ocupa la pantalla; la tarjeta mínima es el aviso fijo.
    assert re.search(
        r"\.pc-mapa \{ position: absolute; inset: 0; \}", ESTILO.read_text(encoding="utf-8")
    )
    assert "Cartografía informativa, no es un deslinde;" in html  # #1108


def test_ca3_base_casi_monocroma_camino_en_color_y_hueco_ambar_con_etiqueta(tmp_path: Path) -> None:
    """CA3. Dado el modo Caminos, cuando se ve el mapa, entonces la base es casi monocroma, el
    camino es el único color y el hueco se dibuja en ámbar punteado con la etiqueta «Indicio a
    verificar»; sin rojo ni resaltado de finca; las atribuciones y avisos de cada capa encendida
    siguen visibles. Los valores concretos (colores, trazos, contraste) viven en
    `estilos-capas.js` y los fija el ADR."""
    assert_node_tests_pass("H856 CA3:", tmp_path, minimum=2)
    css = ESTILO.read_text(encoding="utf-8")
    # #1126: la base atenuada vale para las tres pestañas (Conoce, Recorre y Cuida).
    for modo in ("conoce", "recorre"):
        assert f'body[data-modo="{modo}"] #mapa .pc-fondo--mapa,' in css, modo
    assert re.search(
        r'body\[data-modo="cuida"\] #mapa \.pc-fondo--mapa \{ opacity: 0\.\d+; \}', css
    )
    # La atribución de Leaflet sube por encima del dock en móvil (nunca queda tapada).
    assert "--modos-alto" in _movil(css)
    assert ".leaflet-tooltip.pc-etiqueta-indicio" in css
    adr = next((RAIZ / "docs" / "adr").glob("0154-el-visor-*.md")).read_text(encoding="utf-8")
    assert "#0072b2" in adr and "#e69f00" in adr


def test_ca4_fila_de_ajustes_con_dos_o_tres_ajustes_y_mas_n(tmp_path: Path) -> None:
    """CA4. Dado el modo Caminos, cuando se mira la fila de ajustes, entonces hay dos o tres ajustes
    propios del modo (propuesta: Indicios, Camino actual y Fondo Mapa/Ortofoto) y un botón «+N»
    (N = capas no encendidas por el modo o no mostradas en la fila) que abre una hoja inferior."""
    assert_node_tests_pass("H856 CA4:", tmp_path)
    mas = _por_id(_arbol(), "mas-capas")
    assert mas.tag == "button" and mas.attrs.get("aria-controls") == "panel-contenido"
    assert _por_id(_arbol(), "ajustes").attrs.get("role") == "group"
    for selector in (".pc-ajuste", ".pc-mas", ".pc-ajuste-fondo__opcion"):
        decl = _declaraciones_de(selector)
        assert _px(decl["min-height"]) >= 44 and _px(decl["min-width"]) >= 44, selector


def test_ca5_hoja_con_los_interruptores_agrupados(tmp_path: Path) -> None:
    """CA5. Dado el «+N» pulsado, cuando se abre la hoja inferior, entonces contiene todos los
    interruptores actuales agrupados (Oficiales, Actuales, Históricas, Indicios, Contexto; un grupo
    sin capas no se muestra), cada uno con su texto actual, su recuento y su estado; se cierra con
    la asa, con Escape y tocando fuera; el foco entra y vuelve al botón «+N»; cada interruptor mide
    al menos 44 × 44 px."""
    assert_node_tests_pass("H856 CA5:", tmp_path)
    raiz = _arbol()
    contenido = _por_id(raiz, "panel-contenido")
    grupos = [
        n for n in contenido.descendientes() if n.tag == "fieldset" and n.attrs.get("data-grupo")
    ]
    leyendas = []
    for g in grupos:
        leyenda = next(h for h in g.hijos if h.tag == "legend")
        leyendas.append((g.attrs["data-grupo"], leyenda))
    assert [g for g, _ in leyendas] == ["oficiales", "actuales", "indicios", "contexto"]
    html = INDEX.read_text(encoding="utf-8")
    for titulo in ("Oficiales", "Actuales", "Estado de los caminos", "Contexto"):  # #1108
        assert f"<legend>{titulo}</legend>" in html
    assert "Históricas" not in html, "un grupo sin capas no se escribe"
    for ident in (
        "vias_pecuarias",
        "camino_actual",
        "discrepancias",
        "discrepancias_informativas",
        "candidatos",
        *CONTEXTO,
    ):
        for prefijo in ("capa", "recuento", "estado"):
            nodo = _por_id(raiz, f"{prefijo}-{ident}")
            assert contenido in nodo.ancestros(), (prefijo, ident)
    fila = _declaraciones_de(".pc-capa__fila")
    assert _px(fila["min-height"]) >= 44
    switch = _declaraciones_de(".pc-switch")
    assert _px(switch["width"]) >= 44
    app = (SITE / "app.js").read_text(encoding="utf-8")
    assert (
        "cerrarHojaCapas()" in app
        and "masCapas.focus()" in app
        and 'addEventListener("pointerdown"' in app
    )
    # Escape pliega la hoja antes que la ficha.
    escape = app[app.index('if (evento.key !== "Escape") return;') :]
    assert escape.index("cerrarHojaCapas()") < escape.index("controlador.cerrarFicha(")


def test_ca6_cambios_conservados_en_el_modo_y_perdidos_al_cambiar(tmp_path: Path) -> None:
    """CA6. Dado un interruptor cambiado en la hoja, cuando se vuelve a mostrar el modo, entonces
    el cambio se conserva mientras no se cambie de modo; al cambiar de modo y volver, las capas
    vuelven a las del modo (sin memoria entre sesiones)."""
    assert_node_tests_pass("H856 CA6:", tmp_path)
    for nombre in ("modos.js", "controlador.js", "app.js", "vista.js"):
        assert "localStorage" not in (SITE / nombre).read_text(encoding="utf-8").replace(
            "globalThis.localStorage", ""
        ), nombre


def test_ca7_capas_de_contexto_solo_desde_la_hoja(tmp_path: Path) -> None:
    """CA7. Dadas las capas de contexto (montes de utilidad pública, cauces, planeamiento,
    nomenclátor), cuando se usa cualquier modo, entonces solo se encienden desde la hoja y no
    pertenecen a ningún modo (decisión del fundador, 21-12-2026)."""
    assert_node_tests_pass("H856 CA7:", tmp_path)
    config = (SITE / "config.js").read_text(encoding="utf-8")
    for ident in CONTEXTO:
        bloque = config[config.index(f'id: "{ident}"') :]
        bloque = bloque[: bloque.index("orden:")]
        assert 'grupo: "contexto"' in bloque, ident
        assert "visibleInicial: false" in bloque, ident


def test_ca8_leyenda_solo_de_capas_encendidas(tmp_path: Path) -> None:
    """CA8. Dada la leyenda, cuando hay capas encendidas, entonces solo lista las encendidas en ese
    momento; con una capa apagada desde la hoja desaparece su entrada."""
    assert_node_tests_pass("H856 CA8:", tmp_path)
    leyenda = _por_id(_arbol(), "leyenda")
    assert leyenda.tag == "ul" and leyenda.hijos == []


def test_ca9_enlaces_antiguos_siguen_valiendo_y_modo_solo_si_no_es_el_de_por_defecto(
    tmp_path: Path,
) -> None:
    """CA9. Dado el modo Caminos y un enlace `?municipio=&tramo=` existente, cuando se abre,
    entonces el comportamiento es el de hoy (ficha del tramo abierta, encuadre) sobre el modo
    Caminos; los enlaces antiguos siguen valiendo. El modo se refleja en el enlace solo si no es el
    de por defecto (`modo=<id>` en `enlace.js`)."""
    assert_node_tests_pass("H856 CA9:", tmp_path)
    # Los tests de enlace de #185, #405 y #459 siguen en verde con el mismo formato.
    assert_node_tests_pass("H185 CA4|H405 CA6|H459 CA4", tmp_path, minimum=4)
    medicion = (SITE / "medicion.js").read_text(encoding="utf-8")
    assert "modo" not in re.sub(r"//.*", "", medicion), "la medición no lee el modo"


def test_ca10_teclado_lector_de_pantalla_y_anuncio(tmp_path: Path) -> None:
    """CA10. Dado el teclado y un lector de pantalla, cuando se recorre la barra, la fila y la hoja,
    entonces el orden de tabulación es lógico, los nombres accesibles son los textos visibles y el
    cambio de modo se anuncia (`aria-live`)."""
    assert_node_tests_pass("H856 CA10:", tmp_path)
    raiz = _arbol()
    anuncio = _por_id(raiz, "anuncio-modo")
    assert anuncio.attrs.get("role") == "status" and anuncio.attrs.get("aria-live") == "polite"
    hoja = next(n for n in raiz.descendientes() if "pc-cuerpo" in n.attrs.get("class", "").split())
    assert hoja not in anuncio.ancestros(), "el anuncio va fuera de la hoja"
    # Orden del DOM (el de tabulación): cabecera, modos, ajustes, leyenda, hoja.
    html = INDEX.read_text(encoding="utf-8")
    posiciones = [
        html.index(f'id="{i}"')
        for i in ("buscar", "modos", "ajustes", "mas-capas", "leyenda", "plegar")
    ]
    assert posiciones == sorted(posiciones)
    # Ningún tabindex positivo y foco visible en los controles nuevos.
    assert not re.search(r'tabindex="[1-9]', html)
    css = ESTILO.read_text(encoding="utf-8")
    assert ":focus-visible { outline: 3px solid var(--color-focus)" in css
    assert "@media (prefers-reduced-motion: reduce)" in css


def test_ca11_escritorio_con_modos_en_el_panel_sin_desbordes() -> None:
    """CA11. Dado el escritorio (≥ 1024 px), cuando se abre el visor, entonces la barra de modos y
    los ajustes caben en el panel lateral sin romper el diseño actual; sin desbordes horizontales a
    375 px ni a 1280 px."""
    raiz = _arbol()
    panel = next(n for n in raiz.descendientes() if n.attrs.get("class") == "pc-panel")
    dock = _por_id(raiz, "dock")
    assert panel in dock.ancestros()
    css = ESTILO.read_text(encoding="utf-8")
    # La fila de ajustes salta de línea en vez de desbordar; los interruptores se pliegan tras «+N».
    assert re.search(r"\.pc-ajustes \{[^}]*flex-wrap: wrap;", css)
    assert re.search(r"\.pc-leyenda \{[^}]*flex-wrap: wrap;", css)
    assert 'body:not([data-panel="abierto"]) .controles { display: none; }' in css
    # El ámbito, el aviso y el pie siguen fuera de `.controles` (siempre visibles en escritorio).
    controles = next(n for n in raiz.descendientes() if n.attrs.get("class") == "controles")
    for ident in ("ambito-nombre", "kit-campo"):
        assert controles not in _por_id(raiz, ident).ancestros()


@pytest.mark.integration
def test_ca12_capturas_a_375_y_escritorio_adjuntas() -> None:
    """CA12. [integración] Dado el visor servido y revisado con capturas del navegador, cuando se
    capturan 375 px y escritorio en modo Caminos con la hoja cerrada y abierta, entonces las
    capturas se adjuntan a la PR y se ven los criterios anteriores."""
    capturas = sorted(CAPTURAS.glob("*.png"))
    nombres = {p.name for p in capturas}
    assert 4 <= len(capturas) <= 8, nombres
    for esperado in (
        "movil-claro.png",
        "hoja-movil-claro.png",
        "escritorio-claro.png",
        "hoja-escritorio-claro.png",
    ):
        assert esperado in nombres
    for p in capturas:
        assert p.stat().st_size < 400_000, p.name
        assert p.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_ca13_la_tabla_modos_manda(tmp_path: Path) -> None:
    """CA13. (arquitecto) Dada la tabla `MODOS` con un segundo modo de prueba inyectado en el
    controlador, cuando se construye la barra y se cambia de modo, entonces la barra tiene un botón
    por entrada y en el orden de la tabla, cada modo enciende solo sus capas y aplica su fondo y su
    paleta, y un enlace con `modo=` desconocido, mal formado o igual al de por defecto abre el modo
    por defecto y se reescribe sin `modo`. Así una hermana (#864, #865, #866) solo añade una entrada
    y lo suyo."""
    assert_node_tests_pass("H856 CA13:|unidad: H856", tmp_path, minimum=3)
    modos = (SITE / "modos.js").read_text(encoding="utf-8")
    assert not re.search(r"^\s*import\b", modos, re.MULTILINE)
    assert "document" not in modos and "window" not in modos


def test_ca14_paleta_hilo_roto_sin_rojo_y_contraste(tmp_path: Path) -> None:
    """CA14. (arquitecto) Dada la paleta `hiloRoto` de `estilos-capas.js`, cuando se recorren sus
    colores en claro y en oscuro, entonces ninguno con croma ≥ 0,25 tiene el tono por debajo de 35°
    ni desde 330° (sin rojo ni bermellón); los tonos ámbar (35°–75°) solo los llevan claves de
    indicio y de tramo a verificar; cada línea de las claves que usan las capas del modo contrasta
    al menos 3:1 con su halo (WCAG 1.4.11), y `BASE` sigue idéntica al original de
    `docs/design-system/` (el test de #165 no cambia)."""
    assert_node_tests_pass("H856 CA14:", tmp_path)
    assert_node_tests_pass("H165 CA1:", tmp_path)
    # Las muestras siguen la paleta con tokens del sistema de diseño (copia fiel en docs/).
    for ruta in (SITE / "css" / "tokens.css", RAIZ / "docs/design-system/site/css/tokens.css"):
        tokens = ruta.read_text(encoding="utf-8")
        # #1108: el estado de los caminos es neutro, sin ámbar; #1126: punto claro con contorno.
        assert "--capa-hilo-camino: #0072b2" in tokens and "--capa-hilo-indicio: #f5f5f5" in tokens


def test_ca15_invariantes_sobre_la_estructura_nueva() -> None:
    """CA15. (arquitecto) Dados los tests de otras historias que fijan el marcado y los estados
    iniciales del panel (al menos #85, #95, #114, #165, #166, #171, #185, #226, #355, #402, #633,
    #825 y `tests/site/visor.test.mjs`), cuando se reestructura el panel y los indicios pasan a
    encenderse por el modo, entonces se reescriben para probar lo mismo sobre la estructura nueva,
    sin relajarlos (lección de #166): siguen probadas las invariantes de aviso, palabras vetadas,
    atribución visible, filas `capa-<id>`/`recuento-<id>`/`estado-<id>` y capas de contexto
    apagadas."""
    html = INDEX.read_text(encoding="utf-8")
    # Aviso fijo y aviso del panel.
    assert "Cartografía informativa, no es un deslinde;" in html  # #1108
    # #1126: el aviso de NOTICE va en la línea de licencias, con la atribución de la capa.
    assert (
        "Vías pecuarias (Comunidad de Madrid, CC BY 4.0): es cartografía de carácter informativo,"
        " no un deslinde." in html
    )
    assert "<strong>Aviso:</strong>" not in html
    # Atribución visible: pies de las hojas y control de Leaflet por encima del dock.
    assert 'id="panel-atribucion"' in html and 'id="ficha-atribucion"' in html
    # Palabras vetadas y referencias catastrales: ni en el HTML ni en los módulos nuevos.
    textos = [html] + [(SITE / n).read_text(encoding="utf-8") for n in ("modos.js", "config.js")]
    for texto in textos:
        bajo = texto.lower()
        for palabra in BANNED_WORDS:
            assert not re.search(rf"\b{re.escape(palabra.lower())}\b", bajo), palabra
        assert not CADASTRAL_REFERENCE_RE.search(re.sub(r"<[^>]+>", " ", texto))
    # Contexto apagado de entrada.
    for ident in CONTEXTO:
        assert re.search(rf'id="capa-{ident}" name="{ident}">', html)
    # Los tests de otras historias reescritos siguen nombrando lo que fijaban.
    t166 = (RAIZ / "tests/acceptance/test_historia_166.py").read_text(encoding="utf-8")
    assert re.search(r'"contexto": \[\s*"montes_utilidad_publica"', t166)

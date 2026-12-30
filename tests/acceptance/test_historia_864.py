"""Historia #864: modo Historia del visor (cortina entre un vuelo antiguo y la ortofoto actual).

Visor: tests de módulo de `tests/site/visor.test.mjs` con el prefijo «H864 CAn» o «unidad: H864»
(`cortina.js` puro, `vista-cortina.js` con un documento falso, `mapa.js` con una librería de mapas
falsa y el controlador con la tabla `MODOS` real, el reproductor doble de #862 y la colección de
tramos a verificar con `recorrido` de #879), más comprobaciones estáticas de `site/` y de las
capturas. ADR 0161.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.domain.public_card import BANNED_WORDS
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE
from tests.pr_diff_support import diff_de_la_historia, es_pasada_de_datos
from tests.site.nodo import _node_json, assert_node_tests_pass

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
ESTILO = SITE / "estilo.css"
CAPTURAS = RAIZ / "docs" / "diseno" / "capturas" / "modo-historia-864"
NUEVOS = ("cortina.js", "vista-cortina.js")
# Literales del comentario del refinador en la issue (#864, issuecomment-7954284055), tal cual.
# #1126 (ADR 0181): la comparación pasa a la ficha del tramo; se quitan «sinDatos» y «sinTramo»
# (ya no hay comparación sin tramo), el botón del reproductor pasa a «Ver vuelo a vuelo» y llegan
# «Cerrar la comparación» y la frase sin vuelos del IGN.
LITERALES = (
    "¿Cómo era antes?",
    "Izquierda: {periodo}. Derecha: ortofoto actual.",
    "Vuelo de la izquierda",
    "Posición de la cortina",
    "{p} % con {periodo}",
    "No hay vuelos antiguos del IGN para comparar aquí. Puedes verlos vuelo a vuelo.",
    "Acércate más para ver la cortina.",
    "Ver vuelo a vuelo",
    "Cerrar la comparación",
    "Las imágenes muestran el terreno en cada vuelo disponible; no prueban por sí solas que "
    "no se pueda pasar.",
)
SIN_ACUSACION = ("ilegal", "usurpación", "usurpado", "invasión", "cortado", "cortada", "culpa")


def _textos(tmp_path: Path) -> Any:
    guion = (
        'import { CONFIG, HISTORIA_TEXTOS_VALIDACION } from "./config.js";'
        'import { MODOS } from "./modos.js";'
        "console.log(JSON.stringify({ textos: CONFIG.textos.historia,"
        " marca: HISTORIA_TEXTOS_VALIDACION,"
        " config: CONFIG.historia, recorrido: CONFIG.textos.recorrido,"
        " aviso: CONFIG.textos.revisionIndicios.avisoImagenes,"
        " modos: MODOS.map((m) => ({ id: m.id, nombre: m.nombre })) }));"
    )
    return _node_json(tmp_path, guion)


def _bloque_css(selector: str) -> str:
    css = ESTILO.read_text(encoding="utf-8")
    m = re.search(re.escape(selector) + r" \{([^}]*)\}", css)
    assert m, selector
    return m.group(1)


def test_ca1_cuarto_boton_historia_y_sin_marca_la_barra_de_hoy(tmp_path: Path) -> None:
    """CA1. Dada la tabla `MODOS`, cuando se arranca el visor con los textos del modo validados,
    entonces la barra tiene un cuarto botón «Historia» tras los existentes; con la marca de textos
    a `null` la barra es la de hoy, byte a byte."""
    assert_node_tests_pass("H864 CA13:|H864 CA9:", tmp_path, minimum=3)
    datos = _textos(tmp_path)
    # #1126 (ADR 0181): la comparación ya no es un botón de la barra sino de la ficha; la barra
    # tiene las tres pestañas y ningún modo lleva cortina, con marca o sin ella.
    assert [m["id"] for m in datos["modos"]] == ["conoce", "recorre", "cuida"]
    assert all("cortina" not in m for m in datos["modos"])
    app = (SITE / "app.js").read_text(encoding="utf-8")
    assert "lista: modos.MODOS," in app and "m.cortina" not in app
    # Sin la marca no hay tarjeta: el controlador no recibe `historia` y la ficha abre el
    # reproductor.
    assert "HISTORIA_TEXTOS_VALIDACION === null || !raizHistoria" in app


def test_ca2_ortofoto_de_base_y_el_vuelo_mas_antiguo_a_la_izquierda(tmp_path: Path) -> None:
    """CA2. Dado el modo Historia en un municipio con `recorrido` (colección con ≥ 2 vuelos), cuando
    se abre, entonces la base es la ortofoto actual, a la izquierda de una cortina se ve el vuelo
    elegido (por defecto el más antiguo con cobertura) y a la derecha la ortofoto; la línea de la
    tarjeta dice qué vuelo es la izquierda y qué es la derecha."""
    assert_node_tests_pass("H864 CA2:", tmp_path)
    # #1126: la base de la comparación es la ortofoto (`FONDO_CORTINA`), que el controlador pone al
    # abrirla desde la ficha y quita al cerrarla.
    modos = (SITE / "modos.js").read_text(encoding="utf-8")
    assert 'export const FONDO_CORTINA = "ortofoto";' in modos
    assert "fondo: modos.FONDO_CORTINA," in (SITE / "app.js").read_text(encoding="utf-8")


def test_ca3_tirador_nativo_que_sigue_al_mapa_y_sin_desborde(tmp_path: Path) -> None:
    """CA3. Dada la cortina, cuando se arrastra el tirador, se pulsa en el mapa o se usan ← →
    (Inicio, Fin), entonces la línea se mueve y el recorte sigue al mapa al desplazarlo y al hacer
    zoom; el control es un `input[type=range]` nativo con nombre accesible, el objetivo táctil es de
    44 px como mínimo y a 375 px no hay desborde horizontal."""
    assert_node_tests_pass("H864 CA3:", tmp_path, minimum=2)
    control = _bloque_css(".pc-cortina__control")
    assert "height: var(--tap)" in control and "pointer-events: auto" in control
    for pulgar in ("::-webkit-slider-thumb", "::-moz-range-thumb"):
        bloque = _bloque_css(".pc-cortina__control" + pulgar)
        assert "width: var(--tap)" in bloque and "height: var(--tap)" in bloque
    # La franja ocupa lo que no tapan los paneles (no el ancho de la ventana): sin desborde.
    franja = _bloque_css(".pc-cortina")
    assert "left: var(--cortina-izquierda" in franja and "right: var(--cortina-derecha" in franja
    mapa = (SITE / "mapa.js").read_text(encoding="utf-8")
    assert 'mapa.on?.("move zoom zoomend viewreset resize", recortarCortina)' in mapa
    assert "clipPath" in mapa


def test_ca4_una_capa_del_vuelo_en_curso_con_su_atribucion(tmp_path: Path) -> None:
    """CA4. Dado el selector de vuelo (de la izquierda), cuando se cambia, entonces la cortina
    muestra ese vuelo, la atribución del mapa pasa a la de ese vuelo (más la de la ortofoto actual)
    y solo hay peticiones a teselas del vuelo en curso; cambiar a otro modo quita la capa y sus
    peticiones."""
    assert_node_tests_pass("H864 CA4:|H864 CA3: mapa.js", tmp_path, minimum=2)


def test_ca5_sin_datos_o_sin_zoom_una_frase_fija_y_ninguna_tesela(tmp_path: Path) -> None:
    """CA5. Dado un municipio sin `recorrido`, sin zoom suficiente o sin municipio abierto, cuando
    se entra en el modo, entonces la cortina no se dibuja, la tarjeta dice con una frase fija qué
    falta (acércate / elige un municipio con datos), sin teselas históricas pedidas y sin error en
    consola."""
    assert_node_tests_pass("H864 CA5:", tmp_path)
    datos = _textos(tmp_path)
    assert datos["textos"]["sinVuelos"] == LITERALES[5]  # #1126: antes «sinDatos»
    assert "sinDatos" not in datos["textos"] and "sinTramo" not in datos["textos"]
    assert datos["textos"]["lejos"] == LITERALES[6]
    assert isinstance(datos["config"]["zoomMinimo"], int)


def test_ca6_el_boton_abre_el_reproductor_de_862(tmp_path: Path) -> None:
    """CA6. Dado un tramo abierto en el modo Historia, cuando se pulsa «Ver cómo ha cambiado»,
    entonces se abre el reproductor de #862 con el recorrido de ese tramo (mismo `crearReproductor`,
    mismos avisos y cierre «Indicio a verificar» / «Tramo a verificar»); sin tramo abierto el botón
    está desactivado y la tarjeta dice por qué."""
    assert_node_tests_pass("H864 CA6:", tmp_path)
    app = (SITE / "app.js").read_text(encoding="utf-8")
    assert "alVerRecorrido: () => controlador?.abrirRecorrido()" in app
    # El reproductor no se toca (#862): ni vista-reproductor.js ni reproductor.js en el diff.
    cambios = diff_de_la_historia(864, "site/reproductor.js", "site/vista-reproductor.js")
    assert not cambios


def test_ca7_trazo_fino_indicios_apagados_y_avisos_visibles(tmp_path: Path) -> None:
    """CA7. Dado el modo Historia, cuando se ve el mapa, entonces las vías pecuarias y el camino
    actual van en trazo fino y los indicios son un ajuste apagado por defecto; sin rojo, sin
    resaltado de finca, sin lenguaje de acusación; los avisos fijos («no es un deslinde», aviso de
    imágenes) y las atribuciones de cada capa siguen visibles y la cortina no tapa ninguno."""
    assert_node_tests_pass("H864 CA7:", tmp_path)
    datos = _textos(tmp_path)
    assert datos["textos"]["aviso"] == datos["aviso"], (
        "copia literal del aviso aprobado (ADR 0155 §4)"
    )
    html = (SITE / "index.html").read_text(encoding="utf-8")
    assert "Cartografía informativa, no es un deslinde;" in html  # #1108
    # La línea va en el mapa por debajo de controles (1000) y avisos; el tirador, a 2/3 de alto.
    linea = _bloque_css(".pc-cortina-linea")
    assert "z-index: 450" in linea and "pointer-events: none" in linea
    estilos = (SITE / "estilos-capas.js").read_text(encoding="utf-8")
    assert 'hiloFino: { claro: hiloRoto("claro"), oscuro: hiloRoto("oscuro") }' in estilos
    # Sin rojo: la paleta reutiliza los colores de «hilo roto» (test de tono de #856).
    assert_node_tests_pass("H856 CA14:", tmp_path)


def test_ca8_enlace_con_vuelo_solo_en_historia(tmp_path: Path) -> None:
    """CA8. Dado el enlace, cuando se abre `?modo=historia&municipio=…` (y opcionalmente
    `vuelo=<periodo>`), entonces se restaura el modo y el vuelo; un `vuelo` que no está en la tabla
    del municipio se ignora y se reescribe el enlace sin él; `vuelo=` solo se lee y escribe con
    `modo=historia`; la posición de la cortina no va al enlace; los enlaces sin `modo` o con
    `historia=1` valen lo mismo que antes."""
    assert_node_tests_pass("H864 CA8:", tmp_path)
    assert_node_tests_pass("H862 CA1:|H856 CA9:|H185 CA", tmp_path)
    enlace = (SITE / "enlace.js").read_text(encoding="utf-8")
    assert "cortina" not in re.sub(r"//.*", "", enlace), "la posición de la cortina no va al enlace"


def test_ca9_teclado_lector_y_movimiento_reducido(tmp_path: Path) -> None:
    """CA9. Dado el teclado y un lector de pantalla, cuando se recorre la tarjeta del modo, entonces
    el orden de tabulación es lógico (selector de vuelo, cortina, botón del reproductor), los
    nombres accesibles son los textos visibles, el cambio de modo se anuncia («Modo Historia») y con
    `prefers-reduced-motion` no hay animación al mover la cortina."""
    assert_node_tests_pass("H864 CA9:", tmp_path, minimum=2)
    css = ESTILO.read_text(encoding="utf-8")
    inicio = css.index("/* --- Modo Historia (historia #864")
    fin = css.index("/* --- Móvil", inicio)
    assert "transition" not in css[inicio:fin] and "animation" not in css[inicio:fin]
    assert ":focus-visible::-webkit-slider-thumb" in css


def test_ca10_url_solo_de_la_plantilla_validada_y_config_sin_urls(tmp_path: Path) -> None:
    """CA10. Dada la URL de cada vuelo, cuando se construye la capa, entonces se obtiene solo de la
    `plantilla_url` ya validada (servidor en la lista blanca de #862: IGN histórico, y la IDEM si el
    diseñador la verifica), con una función pura y estricta (`capa=` con patrón cerrado, sin otro
    parámetro libre); `config.js` no gana ninguna URL (el test de #85 CA1 sigue en verde)."""
    assert_node_tests_pass("H864 CA10:|unidad: H864", tmp_path, minimum=2)
    assert_node_tests_pass("CA1:", tmp_path)
    config = (SITE / "config.js").read_text(encoding="utf-8")
    inicio = config.index("historia: Object.freeze({\n    zoomMinimo")  # #1126: en varias líneas
    assert "http" not in config[inicio : config.index("\n  }),", inicio)]
    textos = config[config.index("    historia: Object.freeze({\n      titulo") :]
    assert "http" not in textos[: textos.index("}),")]


def test_ca11_textos_tras_su_marca_con_huella(tmp_path: Path) -> None:
    """CA11. Dados los textos nuevos, cuando se ven, entonces están en `CONFIG.textos.historia` tras
    la marca `HISTORIA_TEXTOS_VALIDACION` (fecha, comentario y sha256 como
    `RECORRIDO_TEXTOS_VALIDACION`); mientras sea `null`, el modo no entra en la barra; un test exige
    que la huella cuadre."""
    datos = _textos(tmp_path)
    valores = json.dumps(datos["textos"], ensure_ascii=False)
    for literal in LITERALES:
        assert json.dumps(literal, ensure_ascii=False) in valores, literal
    # #1126: el botón de la ficha («Ver cómo ha cambiado», de #862) abre la comparación; el de la
    # tarjeta abre el reproductor y se llama distinto (no hay dos controles con el mismo nombre).
    assert datos["textos"]["boton"] != datos["recorrido"]["boton"]
    assert datos["recorrido"]["boton"] == "Ver cómo ha cambiado"
    marca = datos["marca"]
    huella = hashlib.sha256(
        json.dumps(
            datos["textos"], sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
    ).hexdigest()
    if marca is not None:
        assert marca["sha256"] == huella, "textos cambiados sin renovar la marca"
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", marca["fecha"])
        assert "#864" in marca["comentario"] and "github.com" not in marca["comentario"]
    for texto in (valores, (SITE / "vista-cortina.js").read_text(encoding="utf-8")):
        bajo = texto.lower()
        for palabra in [*BANNED_WORDS, *SIN_ACUSACION]:
            assert not re.search(rf"\b{re.escape(palabra.lower())}\b", bajo), palabra
        assert not CADASTRAL_REFERENCE_RE.search(texto)


@pytest.mark.integration
def test_ca12_capturas_adjuntas() -> None:
    """CA12. [integración] Dado el visor servido con una colección sintética con `recorrido`, cuando
    se capturan 375 px y escritorio (modo Historia con y sin tramo, cortina a la mitad, reproductor
    abierto desde el modo), entonces las capturas se adjuntan a la PR; una petición real de teselas
    del IGN en 3857 da imagen en un vuelo con cobertura."""
    capturas = sorted(CAPTURAS.glob("*.png"))
    nombres = {p.name for p in capturas}
    assert 4 <= len(capturas) <= 8, nombres
    for esperado in (
        "historia-movil-claro.png",
        "historia-escritorio-claro.png",
        "tramo-movil-oscuro.png",
        "tramo-escritorio-oscuro.png",
        "reproductor-escritorio-claro.png",
    ):
        assert esperado in nombres
    for p in capturas:
        assert p.stat().st_size < 400_000, p.name
        assert p.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


@pytest.mark.integration
@pytest.mark.red
def test_ca12_una_tesela_real_del_ign_en_3857() -> None:
    """CA12 (red). Un `GetMap` de 256 px del AMS 1956-1957 en EPSG:3857 sobre Colmenar de Oreja,
    como los que pide la cortina, da una imagen JPEG con CORS abierto."""
    url = (
        "https://www.ign.es/wms/pnoa-historico?service=WMS&request=GetMap&version=1.3.0"
        "&layers=AMS_1956-1957&styles=&format=image%2Fjpeg&transparent=false&width=256&height=256"
        "&crs=EPSG%3A3857&bbox=-376816,4881358,-376205,4881969"
    )
    peticion = urllib.request.Request(url, headers={"User-Agent": "paso-comun-verificacion/0.1"})
    with urllib.request.urlopen(peticion, timeout=60) as respuesta:  # noqa: S310 (URL fija del IGN)
        cuerpo = respuesta.read()
        assert respuesta.status == 200
        assert respuesta.headers.get("content-type", "").startswith("image/jpeg")
        assert respuesta.headers.get("access-control-allow-origin") == "*"
    assert cuerpo[:3] == b"\xff\xd8\xff" and len(cuerpo) > 4000


def test_ca13_validar_modos_con_cortina_y_controlador_sin_imports(tmp_path: Path) -> None:
    """CA13. (arquitecto) Dado un `MODOS` de prueba con un campo `cortina: true`, cuando se valida,
    entonces `validarModos` exige que el modo incluya capas, que su `fondo` sea la ortofoto y que no
    declare un ajuste de fondo (la base la fija el modo); y el controlador queda sin imports y sin
    DOM (test de `test_visor_modulos.py`)."""
    assert_node_tests_pass("H864 CA13:", tmp_path)
    modulos = RAIZ / "tests" / "site" / "test_visor_modulos.py"
    texto = modulos.read_text(encoding="utf-8")
    assert "def test_controlador_y_config_no_importan_nada_ni_tocan_el_dom" in texto
    assert "def test_cortina_y_su_vista_no_importan_nada_y_solo_app_js_las_importa" in texto


def test_ca14_sin_datos_ni_capas_nuevas_y_peso_en_verde(tmp_path: Path) -> None:
    """CA14. (arquitecto) Dados los presupuestos de peso (`scripts/comprobar_peso_sitio.py`, #881) y
    los límites de #878, cuando se añade el modo, entonces no hay ficheros de datos ni capas nuevas,
    ninguna petición al abrir el visor en otro modo y el peso del sitio sigue en verde."""
    cambios = diff_de_la_historia(864, "site/datos", "scripts/comprobar_peso_sitio.py")
    if cambios is not None and not es_pasada_de_datos():
        assert cambios == []
    spec = importlib.util.spec_from_file_location(
        "peso_864", RAIZ / "scripts" / "comprobar_peso_sitio.py"
    )
    assert spec is not None and spec.loader is not None
    peso = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(peso)
    assert peso.comprobar(SITE) == []
    # Las capas del modo son las que ya existen; ninguna nueva en config.js.
    guion = (
        'import { CONFIG } from "./config.js";'
        "console.log(JSON.stringify(CONFIG.capas.map((c) => c.id)));"
    )
    ids = _node_json(tmp_path, guion)
    assert isinstance(ids, list) and len(ids) == 9
    # En otro modo no hay cortina ni teselas (CA4/CA5); los módulos no piden nada.
    assert_node_tests_pass("H864 CA4:|H864 CA5:", tmp_path, minimum=2)
    for nombre in NUEVOS:
        codigo = (SITE / nombre).read_text(encoding="utf-8")
        assert "fetch(" not in codigo and "localStorage" not in codigo and "caches" not in codigo

"""Historia #862: reproductor del recorrido histórico en el visor (hija C de #859).

Visor: tests de módulo de `tests/site/visor.test.mjs` con el prefijo «H862 CAn» (reproductor.js y
vista-reproductor.js con un documento falso, reloj y carga de imagen inyectados; controlador con un
reproductor doble), más comprobaciones estáticas de `site/` y de las capturas. ADR 0157.
"""

from __future__ import annotations

import colorsys
import hashlib
import importlib.util
import json
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.domain.comparison_image import FLIGHTS
from parcel_intel.domain.public_card import BANNED_WORDS
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE
from tests.pr_diff_support import es_pasada_de_datos
from tests.site.nodo import _node_json, assert_node_tests_pass

pytestmark = pytest.mark.acceptance

VIAS_865 = ("site/datos/vias.json", "site/datos/vias.json.procedencia.json")

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
ESTILO = SITE / "estilo.css"
TOKENS = SITE / "css" / "tokens.css"
CAPTURAS = RAIZ / "docs" / "diseno" / "capturas" / "recorrido-862"
NUEVOS = ("reproductor.js", "vista-reproductor.js")
PROPUESTOS = (
    "Ver cómo ha cambiado",
    "Recorrido por los vuelos de este tramo",
    "Reproducir",
    "Pausar",
    "Repetir",
    "Cerrar recorrido",
    "Vuelo anterior",
    "Vuelo siguiente",
    "Parte anterior",
    "Parte siguiente",
    "Ocultar trazo",
    "Vuelo {n} de {N} · {r} m por píxel",
    "Parte {k} de {n}",
    "{periodo}, vuelo {n} de {N}",
    "Recorrido abierto",
    "Pausado en {periodo}",
    "Fin del recorrido",
    "Recorrido cerrado",
)


def _bloque_css() -> str:
    css = ESTILO.read_text(encoding="utf-8")
    inicio = css.index("/* --- Recorrido por los vuelos (historia #862")
    return css[inicio : css.index("/* --- Modo recorrer (historia #408)")]


def _sin_comentarios(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)


def _tokens(tema: str) -> dict[str, str]:
    """Valores de los tokens en claro (`:root`) u oscuro (`:root[data-tema="oscuro"]`)."""
    texto = TOKENS.read_text(encoding="utf-8")
    raiz = texto[texto.index(":root {") : texto.index("@media (prefers-color-scheme: dark)")]
    valores = dict(re.findall(r"(--[\w-]+):\s*(#[0-9a-fA-F]{6})", raiz))
    if tema == "oscuro":
        oscuro = texto[texto.index(':root[data-tema="oscuro"] {') :]
        oscuro = oscuro[: oscuro.index("}")]
        valores.update(dict(re.findall(r"(--[\w-]+):\s*(#[0-9a-fA-F]{6})", oscuro)))
    return valores


def _luminancia(hex_: str) -> float:
    canales = [int(hex_[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in canales]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contraste(a: str, b: str) -> float:
    la, lb = sorted((_luminancia(a), _luminancia(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _croma_tono(hex_: str) -> tuple[float, float]:
    r, g, b = (int(hex_[i : i + 2], 16) / 255 for i in (1, 3, 5))
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    return (max(r, g, b) - min(r, g, b), h * 360)


def _textos_recorrido(tmp_path: Path) -> Any:
    guion = (
        'import { CONFIG, RECORRIDO_TEXTOS_VALIDACION } from "./config.js";'
        "console.log(JSON.stringify({ textos: CONFIG.textos.recorrido,"
        " marca: RECORRIDO_TEXTOS_VALIDACION, ritmo: CONFIG.recorrido }));"
    )
    return _node_json(tmp_path, guion)


def test_ca1_historia_1_abre_el_reproductor_y_sin_el_nada_cambia(tmp_path: Path) -> None:
    """CA1. Dado `?municipio=<ine>&tramo=<id>&historia=1` de un tramo con recorrido válido, cuando
    carga el visor, entonces se abre el reproductor y empieza a reproducirse desde el primer vuelo
    de la ventana 0; sin el parámetro, la ficha y el enlace no cambian (byte a byte, también
    `escribirEnlace` sin `historia`). Con `historia=1` y un tramo sin recorrido, con recorrido
    inválido o sin tramo, se abre la ficha de siempre y el enlace se reescribe sin `historia`."""
    assert_node_tests_pass("H862 CA1:", tmp_path, minimum=2)
    # Los enlaces de antes siguen leyéndose igual (tests de #185, #405, #459 y #856).
    assert_node_tests_pass("H185 CA|H856 CA9:", tmp_path)
    app = (SITE / "app.js").read_text(encoding="utf-8")
    assert "controlador.iniciar(leerEnlace(location.search));" in app


def test_ca2_boton_ver_como_ha_cambiado_en_la_ficha(tmp_path: Path) -> None:
    """CA2. Dado un tramo con recorrido válido, cuando se abre su ficha, entonces hay un botón «Ver
    cómo ha cambiado» (≥ 44 × 44 px) que abre el reproductor y pone `historia=1` en el enlace; al
    cerrar, se quita. Un tramo sin recorrido válido no lo muestra."""
    assert_node_tests_pass("H862 CA2:", tmp_path)
    css = ESTILO.read_text(encoding="utf-8")
    assert re.search(r"\.pc-boton \{[^}]*min-height: var\(--tap\)", css)
    assert ".pc-ficha__recorrido" in css


def test_ca3_un_paso_por_vuelo_a_distancia_fija_y_corte(tmp_path: Path) -> None:
    """CA3. Dado un recorrido de N vuelos en la ventana activa, cuando se abre, entonces el
    deslizador tiene exactamente N pasos a distancia fija, en el orden de la tabla (cronológico),
    uno por vuelo con imagen en esa ventana; un vuelo sin imagen en la ventana no tiene marca. Tocar
    la pista o pulsar una marca salta al vuelo más cercano y muestra su año y su imagen; el hueco
    visual aparece justo antes del primer vuelo con año de inicio ≥ 2004 y solo si hay vuelos a
    ambos lados."""
    assert_node_tests_pass("H862 CA3:", tmp_path)
    bloque = _bloque_css()
    # Distancia fija: tramos iguales (flex 1 1 0) con el margen de medio pulgar del control nativo.
    assert re.search(r"\.pc-recorrido__tramo \{[^}]*flex: 1 1 0", bloque)
    assert "left: calc(var(--pulgar) / 2); right: calc(var(--pulgar) / 2)" in bloque
    assert re.search(r"\.pc-recorrido__deslizador \{[^}]*height: var\(--tap\)", bloque)
    assert ".pc-recorrido__tramo--corte" in bloque


def test_ca4_ritmo_espera_a_la_imagen_cierre_fijo_y_sin_estado_por_vuelo(tmp_path: Path) -> None:
    """CA4. Dado el reproductor en marcha, cuando avanza, entonces la pausa de cada paso sigue la
    regla del punto 5 (función pura probada con los periodos reales de `FLIGHTS`), no cuenta hasta
    que la imagen carga o falla, el último paso se queda y cierra en «Indicio a verificar»
    (indicios) o «Tramo a verificar» (tramos a verificar), y el botón pasa a «Repetir». No hay
    ningún texto de estado por vuelo («Sin cambios», «Sigue sin verse» no aparecen en ningún sitio
    del visor)."""
    assert_node_tests_pass("H862 CA4:", tmp_path)
    assert len(FLIGHTS) >= 15
    datos = _textos_recorrido(tmp_path)
    assert datos["ritmo"]["pausaBaseMs"] == 900 and datos["ritmo"]["topeMs"] == 2200
    assert datos["textos"]["cierre"] == {
        "indicio": "Indicio a verificar",
        "tramo": "Tramo a verificar",
    }
    for fichero in sorted(SITE.rglob("*")):
        if fichero.suffix not in {".js", ".html", ".css"} or "vendor" in fichero.parts:
            continue
        texto = fichero.read_text(encoding="utf-8")
        assert "Sin cambios" not in texto and "Sigue sin verse" not in texto, fichero


def test_ca5_pie_con_la_atribucion_de_cada_vuelo(tmp_path: Path) -> None:
    """CA5. Dado cada paso, cuando se muestra, entonces el pie lleva la atribución de **ese**
    vuelo (empieza por «Obra derivada de ») y, si el vuelo lo declara, su `aviso_fuente`; cambia
    al cambiar de paso, también al saltar con el deslizador; el texto alternativo de la imagen es
    el `texto_alternativo` del vuelo."""
    assert_node_tests_pass("H862 CA5:", tmp_path)
    assert re.search(
        r"\.pc-recorrido__pie \{[^}]*background: var\(--color-surface\)", _bloque_css()
    )


def test_ca6_ficha_recorrido_estricta(tmp_path: Path) -> None:
    """CA6. Dado el recorrido publicado, cuando el controlador lo lee (función pura
    `fichaRecorrido`, en la línea de `fichaImagenesIndicio`), entonces es **estricto y devuelve
    `null`** (no se ofrece reproductor, la ficha queda como antes) si: la plantilla no tiene
    `{encuadre}`, `{ancho}` y `{alto}` o su servidor no está en la lista blanca (IGN histórico,
    IDEM); un `encuadre` no tiene la forma de cuatro enteros separados por `%2C`; los índices no
    son enteros estrictamente crecientes y en rango; la ventana *k* no existe en
    `imagenes_comparacion`; la atribución no empieza por «Obra derivada de »; hay claves de
    estado, nota, usuario o fecha por vuelo; o, en un indicio, `imagenes_comparacion.aviso` no es
    literalmente uno de los dos textos de `CONFIG.textos`. La URL de cada paso es solo la
    plantilla rellenada; el visor no compone parámetros del `GetMap`."""
    assert_node_tests_pass("H862 CA6:|unidad: H862", tmp_path, minimum=2)
    codigo = re.sub(r"//.*", "", (SITE / "reproductor.js").read_text(encoding="utf-8"))
    assert "GetMap" not in codigo and "layers=" not in codigo


def test_ca7_varias_ventanas_con_selector_de_parte(tmp_path: Path) -> None:
    """CA7. Dado un tramo con varias ventanas, cuando se abre, entonces se reproduce la 0 y
    «Parte 1 de N» con sus botones cambia de parte conservando el año si existe; con una sola
    ventana (siempre en indicios), no hay selector."""
    assert_node_tests_pass("H862 CA7:", tmp_path)


def test_ca8_aviso_del_indicio_siempre_visible(tmp_path: Path) -> None:
    """CA8. Dado un indicio con aviso aprobado, cuando se reproduce, entonces el aviso (literal)
    está visible en todo momento sobre la tarjeta, sin truncar en 375 px (hasta 3 líneas) y sin
    solaparse con la atribución ni la tarjeta."""
    assert_node_tests_pass("H862 CA8:", tmp_path)
    bloque = _bloque_css()
    regla = re.search(r"\.pc-recorrido__aviso \{([^}]*)\}", bloque)
    assert regla is not None
    # En el flujo de la columna (sin posición absoluta), sin recorte ni elipsis.
    assert "flex: none" in regla.group(1)
    for prohibido in ("position: absolute", "overflow: hidden", "text-overflow", "line-clamp"):
        assert prohibido not in regla.group(1)


def test_ca9_movimiento_reducido(tmp_path: Path) -> None:
    """CA9. Dado `prefers-reduced-motion: reduce`, cuando se abre por enlace o botón, entonces no
    hay reproducción automática ni fundido: el reproductor queda pausado en el primer vuelo y
    avanza solo por la persona (deslizador, botones, flechas); «Reproducir» sigue disponible a
    petición."""
    assert_node_tests_pass("H862 CA9:", tmp_path)
    app = (SITE / "app.js").read_text(encoding="utf-8")
    assert 'matchMedia?.("(prefers-reduced-motion: reduce)").matches' in app
    assert "prefers-reduced-motion: reduce" in ESTILO.read_text(encoding="utf-8")


def test_ca10_teclado_lector_de_pantalla_y_contraste(tmp_path: Path) -> None:
    """CA10. Dado el teclado y un lector de pantalla, cuando se usa el reproductor, entonces todos
    los controles son nativos con nombre accesible igual al texto visible, objetivos ≥ 44 × 44 px
    (la pista del deslizador ≥ 44 px de alto), Espacio, ← →, Inicio y Fin funcionan con el foco
    dentro, Escape cierra antes que la ficha, el foco entra en «Reproducir» y vuelve al botón o a
    la ficha, y el anuncio (`aria-live`) cubre apertura, pausa, final y cierre sin leer cada paso;
    contraste ≥ 4,5:1 del texto de la tarjeta y del pie sobre su fondo, y ≥ 3:1 del trazo sobre su
    halo (en claro y oscuro)."""
    assert_node_tests_pass("H862 CA10:", tmp_path)
    html = (SITE / "index.html").read_text(encoding="utf-8")
    assert 'id="anuncio-recorrido" class="pc-oculto" role="status" aria-live="polite"' in html
    app = (SITE / "app.js").read_text(encoding="utf-8")
    escape = app[app.index('if (evento.key !== "Escape") return;') :]
    assert escape.index("controlador.cerrarRecorrido()") < escape.index("controlador.cerrarFicha()")
    for tema in ("claro", "oscuro"):
        t = _tokens(tema)
        for texto, fondo in (
            ("--color-fg", "--color-surface"),
            ("--color-muted", "--color-surface"),
            ("--color-nota-fg", "--color-nota-bg"),
            ("--color-on-accent", "--color-accent"),
        ):
            assert _contraste(t[texto], t[fondo]) >= 4.5, (tema, texto, fondo)
        assert _contraste(t["--capa-hilo-indicio"], t["--capa-hilo-indicio-halo"]) >= 3, tema
        assert _contraste(t["--color-accent"], t["--color-surface"]) >= 3, tema  # pulgar y marcas
    # Textos propuestos: literales y con marca de validación cuando el fundador los apruebe.
    datos = _textos_recorrido(tmp_path)
    valores = json.dumps(datos["textos"], ensure_ascii=False)
    for literal in PROPUESTOS:
        assert json.dumps(literal, ensure_ascii=False) in valores, literal
    marca = datos["marca"]
    huella = hashlib.sha256(
        json.dumps(
            datos["textos"], sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
    ).hexdigest()
    if marca is not None:
        assert marca["sha256"] == huella, "textos cambiados sin renovar la marca"
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", marca["fecha"])
    # Sin marca, app.js no ofrece el reproductor.
    assert "RECORRIDO_TEXTOS_VALIDACION === null" in app


def test_ca11_sin_capas_ni_datos_nuevos_y_peticiones_acotadas(tmp_path: Path) -> None:
    """CA11. Dado el visor, cuando está abierto el reproductor, entonces no se piden capas nuevas,
    no cambia ningún fichero de `site/datos/` ni se aloja una imagen (cero diferencias;
    `scripts/comprobar_peso_sitio.py` sin tocar umbrales), solo se piden al navegador las URL de la
    lista blanca, como mucho 2 a la vez, y cerrar cancela las pendientes. Un test cuenta las
    peticiones al reproducir y al arrastrar el deslizador."""
    assert_node_tests_pass("H862 CA11:", tmp_path)
    cambios = subprocess.run(
        [
            "git",
            "diff",
            "--name-only",
            "origin/main...HEAD",
            "--",
            "site/datos",
            "scripts/comprobar_peso_sitio.py",
        ],
        capture_output=True,
        text=True,
        cwd=RAIZ,
        check=False,
    )
    if cambios.returncode == 0 and not es_pasada_de_datos():
        # #865 CA10 añade `longitud_eje_m` a vias.json a propósito: no cuenta aquí.
        assert [f for f in cambios.stdout.split() if f not in VIAS_865] == []
    spec = importlib.util.spec_from_file_location(
        "peso_862", RAIZ / "scripts" / "comprobar_peso_sitio.py"
    )
    assert spec is not None and spec.loader is not None
    peso = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(peso)
    assert (peso.MAX_GEOJSON_BYTES, peso.MAX_SITE_BYTES, peso.MAX_SITE_GZIP) == (
        3_000_000,
        40_000_000,
        15_000_000,
    )
    assert peso.comprobar(SITE) == []
    for nombre in NUEVOS:
        codigo = (SITE / nombre).read_text(encoding="utf-8")
        assert "fetch(" not in codigo and "localStorage" not in codigo and "caches" not in codigo


def test_ca12_sin_rojo_ambar_solo_en_trazo_y_cierre_y_sin_palabras_vetadas() -> None:
    """CA12. Dado el diseño, cuando se revisa el marcado y las hojas de estilo, entonces no hay rojo
    (la misma comprobación de tono/croma de #856 CA14), el ámbar solo en el cierre y el trazo,
    ninguna palabra vetada (`BANNED_WORDS`), ninguna referencia catastral ni nombre de finca o
    persona, y el encuadre es el de la ventana del tramo (no se muestra ninguna finca)."""
    bloque = _sin_comentarios(_bloque_css())
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", bloque), "solo tokens"
    for tema in ("claro", "oscuro"):
        t = _tokens(tema)
        for regla in re.finditer(r"([^{}]+)\{([^{}]*)\}", bloque):
            selector, cuerpo = regla.group(1).strip(), regla.group(2)
            for token in re.findall(r"var\((--[\w-]+)\)", cuerpo):
                if token not in t:
                    continue
                croma, tono = _croma_tono(t[token])
                if croma < 0.25:
                    continue
                assert 35 <= tono < 330, (tema, selector, token)
                if tono < 75:
                    assert (
                        "pc-recorrido__cierre" in selector
                        or "pc-recorrido__linea-trazo" in selector
                    ), (
                        tema,
                        selector,
                        token,
                    )
    textos = [(SITE / n).read_text(encoding="utf-8") for n in NUEVOS]
    textos.append(_bloque_css())
    for texto in textos:
        bajo = texto.lower()
        for palabra in BANNED_WORDS:
            assert not re.search(rf"\b{re.escape(palabra.lower())}\b", bajo), palabra
        assert not CADASTRAL_REFERENCE_RE.search(texto)
    # El encuadre es el de la ventana publicada: el visor solo rellena la plantilla con él.
    assert "w.encuadre" in (SITE / "reproductor.js").read_text(encoding="utf-8")


def test_ca13_capturas_sin_desbordes_y_tarjeta_baja() -> None:
    """CA13. Dado el reproductor en 375 px y 1280 px, cuando se abre, entonces no hay desbordes
    horizontales, la tarjeta mide ≈ 74 px en móvil sin la franja de aviso, respeta
    `env(safe-area-inset-bottom)` y tapa solo lo previsto (el dock queda oculto). Capturas a 375 px
    y 1280 px, en claro y oscuro, de: primer paso, paso intermedio, último paso con el cierre,
    indicio sin revisar con aviso, tramo con varias partes e imagen no disponible, en
    `docs/diseno/capturas/recorrido-862/` y adjuntas a la PR. [integración]"""
    capturas = sorted(CAPTURAS.glob("*.png"))
    nombres = {p.name for p in capturas}
    assert {
        "movil-claro.png",
        "movil-oscuro.png",
        "escritorio-claro.png",
        "escritorio-oscuro.png",
    } <= nombres
    assert len(capturas) <= 8
    for p in capturas:
        assert p.stat().st_size < 400_000, p.name
        assert p.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    bloque = _bloque_css()
    assert re.search(r"\.pc-recorrido__tarjeta \{[^}]*env\(safe-area-inset-bottom\)", bloque)
    assert re.search(
        r"\.pc-recorrido \{[^}]*position: absolute; inset: 0; z-index: var\(--z-modal\)", bloque
    )
    app = (SITE / "app.js").read_text(encoding="utf-8")
    assert 'document.querySelector(".pc-panel")' in app  # el dock vive en el panel: queda inerte


def test_ca14_historia_no_va_a_la_medicion(tmp_path: Path) -> None:
    """CA14. Dada la medición de visitas, cuando se abre por enlace con `historia=1`, entonces el
    parámetro no se envía a la medición (como `modo`, ADR 0154 §6)."""
    assert_node_tests_pass("H862 CA14:", tmp_path)
    codigo = re.sub(r"//.*", "", (SITE / "medicion.js").read_text(encoding="utf-8"))
    assert "historia" not in codigo


def test_ca15_componente_reutilizable_y_capas_del_visor(tmp_path: Path) -> None:
    """CA15. (arquitecto) Dado un componente `crearReproductor({ recorrido, textos, … })` con la
    reproducción (reloj, carga de imagen, `matchMedia`) inyectada, cuando lo usa otra historia
    (#864), entonces se abre con un recorrido ya validado, sin conocer la ficha ni el enlace; el
    controlador no importa nada, `mapa.js` sigue siendo el único con Leaflet y el DOM solo lo toca
    el módulo de vista (ADR 0037)."""
    assert_node_tests_pass("H862 CA15:", tmp_path)
    for nombre in NUEVOS:
        codigo = _sin_comentarios((SITE / nombre).read_text(encoding="utf-8"))
        codigo = re.sub(r"^\s*//.*$", "", codigo, flags=re.MULTILINE)
        assert not re.search(r"^\s*import\b", codigo, re.MULTILINE), nombre
        assert not re.search(r"\bL\.", codigo), nombre
        assert "document." not in codigo and "window" not in codigo, nombre
    puro = (SITE / "reproductor.js").read_text(encoding="utf-8")
    assert "createElement" not in puro and "documento" not in puro
    vista = (SITE / "vista-reproductor.js").read_text(encoding="utf-8")
    assert "export function crearReproductor({" in vista
    codigo_vista = re.sub(r"//.*", "", _sin_comentarios(vista))
    for ajeno in ("leerEnlace", "escribirEnlace", "abrirFicha", "historia", "fichaRecorrido"):
        assert ajeno not in codigo_vista, ajeno
    controlador = (SITE / "controlador.js").read_text(encoding="utf-8")
    assert not re.search(r"^\s*import\b", controlador, re.MULTILINE)


def test_ca16_los_tests_de_marcado_y_ficha_siguen_sin_relajarse(tmp_path: Path) -> None:
    """CA16. (arquitecto) Dados los tests que fijan marcado y ficha (al menos #456, #457, #736,
    #856 y `tests/site/visor.test.mjs`), cuando se añade el botón y el escenario, entonces siguen
    pasando sin relajarse (lección de #166): la ficha sin recorrido es idéntica."""
    assert_node_tests_pass("H457 |H736 |H856 |H866 |H178 |H208 ", tmp_path, minimum=40)
    assert_node_tests_pass(".*", tmp_path, minimum=400)

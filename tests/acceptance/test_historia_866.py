"""Historia #866: modo Evidencia del visor (una hebra por fuente y confianza).

Visor: tests de módulo de `tests/site/visor.test.mjs` con el prefijo «H866 CAn» (controlador con la
tabla `MODOS` real, vista con un documento falso, `mapa.js` con el Leaflet falso), más
comprobaciones estáticas de `site/`. Enmienda del ADR 0154 (paleta «hebras», rótulo con confianza
y tabla fuente → capa).
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from parcel_intel.domain.public_card import BANNED_WORDS
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE
from tests.acceptance.test_historia_856 import _movil
from tests.site.nodo import assert_node_tests_pass

pytestmark = pytest.mark.acceptance

VIAS_865 = ("site/datos/vias.json", "site/datos/vias.json.procedencia.json")

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
ESTILO = SITE / "estilo.css"
CAPTURAS = RAIZ / "docs" / "diseno" / "capturas" / "evidencia-866"
TOKENS = (
    SITE / "css" / "tokens.css",
    RAIZ / "docs" / "design-system" / "site" / "css" / "tokens.css",
    RAIZ / "infra" / "revision-worker" / "public" / "css" / "tokens.css",
)
LITERALES = (
    "Evidencia",
    "Modo {nombre}",
    "Fuentes del mapa",
    "{nombre} · confianza {nivel}",
    "Confianza del indicio",
    "La confianza indica cuánta evidencia respalda el indicio. No es un dictamen.",
)


def _bloque_modo(ident: str) -> str:
    modos = (SITE / "modos.js").read_text(encoding="utf-8")
    inicio = modos.index(f'id: "{ident}"')
    fin = modos.find("\n  }),", inicio)
    return modos[inicio:fin]


def test_ca1_barra_con_caminos_y_evidencia_y_enlace_de_hoy(tmp_path: Path) -> None:
    """CA1. Dado el visor abierto, cuando carga, entonces la barra de modos tiene exactamente
    Caminos, Evidencia y (desde #865) Ruta, en ese orden (tabla `MODOS`); el de por defecto sigue
    siendo Caminos y un enlace sin `modo=` es byte a byte el de hoy; `?modo=evidencia` abre
    Evidencia y es el único valor nuevo que escribe esta historia."""
    assert_node_tests_pass("H866 CA1:", tmp_path)
    modos = (SITE / "modos.js").read_text(encoding="utf-8")
    assert re.findall(r'^    id: "([a-z]+)"', modos, re.MULTILINE) == [
        "caminos",
        "evidencia",
        "ruta",  # historia #865
        "historia",  # historia #864
    ]
    assert 'MODO_POR_DEFECTO = "caminos"' in modos
    # El contrato del enlace no cambia (solo valida el formato).
    assert "[a-z]{1,20}" in (SITE / "enlace.js").read_text(encoding="utf-8")
    assert_node_tests_pass("H856 CA9:", tmp_path)


def test_ca2_evidencia_enciende_las_capas_de_caminos_y_ninguna_de_contexto(tmp_path: Path) -> None:
    """CA2. Dado el modo Evidencia, cuando se activa, entonces están encendidas `vias_pecuarias`,
    `camino_actual`, `discrepancias` y `candidatos` (mismas capas que Caminos); ninguna capa de
    contexto pertenece al modo (`validarModos` lo sigue exigiendo)."""
    assert_node_tests_pass("H866 CA2:", tmp_path)
    capas = '["vias_pecuarias", "camino_actual", "discrepancias", "candidatos"]'
    assert capas in _bloque_modo("evidencia") and capas in _bloque_modo("caminos")


def test_ca3_hebras_con_color_propio_ambar_solo_en_indicios_y_sin_rojo(tmp_path: Path) -> None:
    """CA3. Dado el modo Evidencia, cuando se ve el mapa, entonces cada hebra tiene color propio y
    distinto del de las demás y del ámbar, conserva el patrón y el grosor de siempre, el ámbar queda
    solo para indicios y tramos a verificar; sin rojo ni bermellón ni resaltado de finca. El fondo
    del modo es «Mapa» como en Caminos."""
    assert_node_tests_pass("H866 CA3:", tmp_path)
    assert 'paleta: "hebras"' in _bloque_modo("evidencia")
    assert 'fondo: "mapa"' in _bloque_modo("evidencia")
    # Las muestras siguen a la paleta con tokens del sistema de diseño (tres copias idénticas).
    copias = [ruta.read_text(encoding="utf-8") for ruta in TOKENS]
    assert copias[0] == copias[1] == copias[2]
    for valor in ("#8f33ff", "#ad33ff"):
        assert f"--capa-hebra-camino: {valor}" in copias[0]
    css = ESTILO.read_text(encoding="utf-8")
    regla = re.search(r'body\[data-paleta="hebras"\] \{([^}]*)\}', css)
    assert regla and "--capa-camino: var(--capa-hebra-camino)" in regla.group(1)
    assert 'body[data-modo="evidencia"] #mapa .pc-fondo--mapa { opacity: 0.72; }' in css
    # El original de estilos-capas.js del backoffice es copia idéntica.
    worker = RAIZ / "infra" / "revision-worker" / "public" / "js" / "estilos-capas.js"
    assert worker.read_bytes() == (SITE / "estilos-capas.js").read_bytes()


def test_ca4_rotulo_con_la_confianza_en_palabras(tmp_path: Path) -> None:
    """CA4. Dado un indicio o candidato en el mapa, cuando se ve a zoom 15 o más, entonces su rótulo
    dice «Indicio a verificar · confianza alta|media|baja» (o «Tramo a verificar · confianza …»):
    con la confianza en palabras tal cual la publica la ficha, sin número ni porcentaje. Un valor
    ausente o desconocido no lleva el sufijo. Mismo reparto de rótulos que en Caminos."""
    assert_node_tests_pass("H866 CA4:", tmp_path)
    assert "confianza: true" in _bloque_modo("evidencia")
    # El reparto de rótulos de #856 sigue en verde.
    assert_node_tests_pass("H856 CA3:", tmp_path, minimum=2)


def test_ca5_leyenda_con_hebras_y_bloque_de_confianza(tmp_path: Path) -> None:
    """CA5. Dado el modo Evidencia, cuando se mira la leyenda, entonces lista las hebras encendidas
    (una entrada por fuente, con su muestra) y un bloque «Confianza del indicio» con las tres
    muestras alta, media y baja y la frase «La confianza indica cuánta evidencia respalda el
    indicio. No es un dictamen.»; solo aparece si el indicio está encendido y cargado."""
    assert_node_tests_pass("H866 CA5:", tmp_path)
    config = (SITE / "config.js").read_text(encoding="utf-8")
    assert f'"{LITERALES[-1]}"' in config
    assert re.search(r"\.pc-leyenda__confianza \{[^}]*flex-basis: 100%;", ESTILO.read_text("utf-8"))


def test_ca6_tabla_de_convergencia_con_la_muestra_de_cada_hebra(tmp_path: Path) -> None:
    """CA6. Dado un indicio abierto en la ficha con el modo Evidencia activo, cuando se lee la tabla
    de convergencia, entonces las filas cuya fuente es una capa del mapa llevan la muestra del color
    de su hebra junto al rótulo; el resto no. En otro modo la tabla es la de hoy. Las filas,
    textos, años, atribuciones y avisos no cambian."""
    assert_node_tests_pass("H866 CA6:", tmp_path, minimum=2)
    # La lista blanca de la tabla (#248) no cambia.
    assert_node_tests_pass("H248 CA6:", tmp_path)


def test_ca7_tres_ajustes_y_mas_n(tmp_path: Path) -> None:
    """CA7. Dado el modo Evidencia, cuando se mira la fila de ajustes, entonces hay tres ajustes:
    «Fuentes del mapa» (enciende y apaga `vias_pecuarias` y `camino_actual` a la vez), «Indicios a
    verificar» y Mapa/Ortofoto; y el «+N» abre la hoja agrupada de siempre. Cambiar de modo y
    volver aplica la regla de #856 CA6."""
    assert_node_tests_pass("H866 CA7:", tmp_path)
    # «Fuentes del mapa» no choca con el botón «Fuentes» de la atribución plegada (#884).
    assert 'boton.append(" Fuentes")' in (SITE / "mapa.js").read_text(encoding="utf-8")
    assert 'texto: "Fuentes del mapa"' in _bloque_modo("evidencia")
    assert 'texto: "Fuentes",' not in _bloque_modo("evidencia")
    assert_node_tests_pass("H856 CA5:|H856 CA6:", tmp_path, minimum=2)


def test_ca8_sin_numeros_vetadas_ni_datos_nuevos(tmp_path: Path) -> None:
    """CA8. Dado cualquier texto o dato del modo, entonces no hay confianza numérica, ninguna
    referencia catastral, ningún nombre de propietario ni palabra de acusación: un test recorre
    los literales nuevos y los datos que el modo lee. No hay ninguna petición ni fichero publicado
    nuevos: `site/datos/` no cambia ni un byte y el peso medido por #881 no cambia."""
    assert_node_tests_pass("H866 CA8:", tmp_path)
    textos = [(SITE / n).read_text(encoding="utf-8") for n in ("modos.js", "config.js")]
    for literal in LITERALES:
        assert any(literal in t for t in textos), literal
        bajo = literal.lower()
        assert not re.search(r"\d|%", literal)
        for palabra in (*BANNED_WORDS, "ilegal", "usurpación", "invasión"):
            assert not re.search(rf"\b{re.escape(palabra.lower())}\b", bajo), palabra
        assert not CADASTRAL_REFERENCE_RE.search(literal)
    # Ningún fetch nuevo: los módulos tocados no piden nada que no pidieran.
    for nombre in ("modos.js", "estilos-capas.js"):
        assert "fetch" not in (SITE / nombre).read_text(encoding="utf-8"), nombre
    # `site/datos/` no cambia respecto a main.
    base = subprocess.run(
        ["git", "merge-base", "HEAD", "origin/main"],
        cwd=RAIZ,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    if base:
        cambio = subprocess.run(
            ["git", "diff", "--name-only", base, "--", "site/datos"],
            cwd=RAIZ,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        # #865 CA10 añade `longitud_eje_m` a vias.json a propósito: no cuenta aquí.
        assert [f for f in cambio.split() if f not in VIAS_865] == [], cambio


def test_ca9_teclado_lector_y_hebras_sin_color(tmp_path: Path) -> None:
    """CA9. Dado el teclado y un lector de pantalla, cuando se cambia a Evidencia, entonces el botón
    queda `aria-pressed="true"`, el cambio se anuncia en la región `aria-live` («Modo Evidencia»),
    el objetivo táctil es de al menos 44 × 44 px, el orden de tabulación es el de #856 y la leyenda
    y la ficha distinguen las hebras también sin color."""
    assert_node_tests_pass("H866 CA9:", tmp_path)
    assert_node_tests_pass("H856 CA10:|H856 CA1:", tmp_path, minimum=2)
    # Sin color: cada hebra conserva su patrón y grosor (la paleta solo sustituye color).
    estilos = (SITE / "estilos-capas.js").read_text(encoding="utf-8")
    assert 'const CAMPOS_PALETA = Object.freeze(["color", "opacity"]);' in estilos


def test_ca10_cabe_en_escritorio_y_movil() -> None:
    """CA10. Dado el escritorio (≥ 1024 px) y el móvil (375 px), cuando se abre el modo, entonces
    la barra, los tres ajustes y la leyenda caben sin desbordes horizontales y sin tapar la
    ficha."""
    css = ESTILO.read_text(encoding="utf-8")
    assert re.search(r"\.pc-ajustes \{[^}]*flex-wrap: wrap;", css)
    assert re.search(r"\.pc-leyenda \{[^}]*flex-wrap: wrap;", css)
    assert re.search(r"\.pc-leyenda__confianza \{[^}]*flex-wrap: wrap;", css)
    # La ficha (hoja inferior en móvil, panel en escritorio) va por encima del dock: el bloque de
    # confianza de la leyenda nunca la tapa.
    ficha = re.search(r"\n\.pc-ficha \{([^}]*)\}", css)
    assert ficha and "z-index: var(--z-sheet)" in ficha.group(1)
    assert re.search(r"\.pc-dock \{[^}]*z-index: var\(--z-panel\)", _movil(css))


def test_ca11_la_tabla_modos_manda_con_dos_entradas(tmp_path: Path) -> None:
    """CA11. Dada la tabla `MODOS` con dos entradas reales, cuando se ejecuta `validarModos` y los
    tests de #856 (CA13 con un modo inyectado), entonces siguen en verde sin relajarlos; el modo se
    añade como una entrada y su paleta `hebras` en `PALETAS`, sin tocar `BASE` ni el contrato de
    enlace."""
    assert_node_tests_pass("H856 CA13:|unidad: H856|H856 CA14:", tmp_path, minimum=4)
    assert_node_tests_pass("H165 CA1:", tmp_path)
    estilos = (SITE / "estilos-capas.js").read_text(encoding="utf-8")
    assert 'hebras: { claro: hebras("claro"), oscuro: hebras("oscuro") }' in estilos


@pytest.mark.integration
def test_ca12_capturas_de_evidencia_y_caminos_adjuntas() -> None:
    """CA12. [integración] Dado el visor servido y revisado con capturas del navegador, cuando se
    capturan 375 px y escritorio en Evidencia (con un indicio abierto, claro y oscuro) y el mismo
    encuadre en Caminos, entonces se adjuntan a la PR."""
    capturas = sorted(CAPTURAS.glob("*.png"))
    nombres = {p.name for p in capturas}
    assert 4 <= len(capturas) <= 8, nombres
    for esperado in (
        "evidencia-movil-claro.png",
        "evidencia-movil-oscuro.png",
        "evidencia-escritorio-claro.png",
        "evidencia-escritorio-oscuro.png",
        "caminos-movil-claro.png",
        "caminos-escritorio-claro.png",
    ):
        assert esperado in nombres
    for p in capturas:
        assert p.stat().st_size < 400_000, p.name
        assert p.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"

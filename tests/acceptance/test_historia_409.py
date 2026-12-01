"""Historia #409: modo recorrer — franja resaltada y aviso de precisión.

La lógica se prueba con los tests de módulo de `tests/site/visor.test.mjs` (prefijo «H409 CAn»),
con dobles del mapa, la vista y la geolocalización. Sin Python de producción.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from tests.site.nodo import assert_node_tests_pass

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]


def test_ca1_franja_de_recorrer_y_via_mas_cercana_distinguida(tmp_path: Path) -> None:
    """CA1. Dado el modo recorrer activo con las vías cargadas, cuando está activo, entonces las
    vías pecuarias se dibujan con el estilo de franja de recorrer (relleno y borde más visibles que
    el normal, constantes en `estilos-capas.js`/`config.js`) y la franja de la vía más cercana a la
    posición se distingue de las demás."""
    assert_node_tests_pass("H409 CA1:", tmp_path)


def test_ca2_el_resalte_sigue_a_la_via_mas_cercana(tmp_path: Path) -> None:
    """CA2. Dado que la posición cambia de vía más cercana (fixture con dos vías), cuando llega la
    nueva posición, entonces el resalte pasa a la nueva vía y la anterior vuelve al estilo de
    franja general; sin posición o «lejos» (> 100 m), ninguna queda destacada."""
    assert_node_tests_pass("H409 CA2:", tmp_path)


def test_ca3_dejar_de_recorrer_restaura_el_estilo_normal(tmp_path: Path) -> None:
    """CA3. Dado «Dejar de recorrer» (o error de permiso), cuando se desactiva el modo, entonces
    todas las capas vuelven exactamente al estilo normal y no queda ningún resalte."""
    assert_node_tests_pass("H409 CA3:", tmp_path)


def test_ca4_aviso_de_precision_siempre_visible_y_no_insistente(tmp_path: Path) -> None:
    """CA4. Dado el modo activo, cuando se muestra el panel de recorrer, entonces el aviso de
    precisión aprobado está visible siempre (no solo al abrir el aviso de respeto de #410), en
    `aria-live` no insistente (no se re-anuncia en cada posición), con el texto exacto de la
    constante."""
    assert_node_tests_pass("H409 CA4:", tmp_path)


def test_ca5_texto_sin_palabras_vetadas_y_con_visto_bueno(tmp_path: Path) -> None:
    """CA5. Dado el aviso, cuando se revisa su texto, entonces no contiene palabras de
    `BANNED_WORDS` ni «denuncia», ni menciona fincas, propietarios o cortes (test que lee las
    palabras vetadas), y la constante lleva su visto bueno del fundador anotado (como
    `CONNECTION_TEXT_VALIDATION`)."""
    assert_node_tests_pass("H409 CA5:", tmp_path)


def test_ca6_sin_cifra_de_anchura_legal(tmp_path: Path) -> None:
    """CA6. Dado que ninguna feature publicada lleva anchura legal, cuando se muestra el modo
    recorrer, entonces no aparece ninguna cifra de anchura legal ni «anchura» alguna inventada
    (salvo la palabra del texto aprobado); el resalte no depende de ningún dato de anchura."""
    assert_node_tests_pass("H409 CA6:", tmp_path)


def test_ca7_sin_red_ni_almacenamiento_ni_enlace(tmp_path: Path) -> None:
    """CA7. Dado el modo activo, cuando se prueba con espías sobre red y almacenamiento (como CA11
    de #408), entonces el resalte y el aviso no añaden llamadas de red, escrituras en
    `localStorage`/cookies ni cambios en el enlace `?municipio=&tramo=`."""
    assert_node_tests_pass("H409 CA7:", tmp_path)


def test_ca8_multipoligono_y_huecos_con_la_via_mas_cercana_de_408(tmp_path: Path) -> None:
    """CA8. Dado el dibujo de la franja, cuando se prueba con una vía en MultiPolygon y otra con
    huecos, entonces se resalta entera sin artefactos (relleno `evenodd`/anillos respetados) y el
    cálculo de «la vía más cercana» sigue siendo el de #408 (no se reimplementa)."""
    assert_node_tests_pass("H409 CA8:", tmp_path)


def test_ca9_no_cambia_site_datos_ni_la_csp(tmp_path: Path) -> None:
    """CA9. Dado el sitio completo, cuando se ejecutan los tests, entonces no cambia ningún
    fichero de `site/datos/` y la CSP del `index.html` no se relaja."""
    assert_node_tests_pass("H409 CA9:", tmp_path)
    estado = subprocess.run(
        ["git", "status", "--porcelain", "site/datos"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert estado.stdout == ""


def test_ca10_contraste_y_sin_animaciones(tmp_path: Path) -> None:
    """CA10 [integración manual]. Dada una captura del visor en móvil de 360 px y en escritorio
    con el modo activo, cuando la revisa el diseñador, entonces el resalte tiene contraste
    suficiente (WCAG no-texto 3:1 con el borde), el aviso es legible sin tapar el mapa ni los
    controles de #408 y #410, y respeta `prefers-reduced-motion`. Aquí se comprueba la parte
    automática (contraste borde/halo y ausencia de animaciones); la captura la hace el diseñador."""
    assert_node_tests_pass("H409 CA10:", tmp_path)

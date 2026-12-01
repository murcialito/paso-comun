"""Historia #408: modo recorrer — posición del usuario y distancia a la vía (en el navegador).

La lógica se prueba con los tests de módulo de `tests/site/visor.test.mjs` (prefijo «H408 CAn»),
con dobles de la geolocalización, el mapa y la vista. El CA15 es manual y no bloquea la fusión.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from tests.site.nodo import assert_node_tests_pass

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]


def test_ca1_recorrer_llama_a_watchposition_y_cambia_el_boton(tmp_path: Path) -> None:
    """CA1. Dado el visor en móvil con las vías cargadas, cuando se pulsa «Recorrer», entonces se
    llama a `watchPosition` una vez, se muestra «Buscando tu posición…» y el botón pasa a «Dejar
    de recorrer»."""
    assert_node_tests_pass("H408 CA1:", tmp_path)


def test_ca2_distancia_a_la_via_mas_cercana(tmp_path: Path) -> None:
    """CA2. Dado el permiso concedido y una posición a 15 m de una vía, cuando llega la posición,
    entonces se muestra «Estás a 15 m de la {nombre}.» con el nombre de la vía más cercana
    (fixture con dos vías, gana la más cercana)."""
    assert_node_tests_pass("H408 CA2:", tmp_path)


def test_ca3_dentro_de_la_franja(tmp_path: Path) -> None:
    """CA3. Dada una posición dentro de la geometría de una vía, cuando llega, entonces se
    muestra «Estás dentro de la franja de la {nombre}.» (fixture con una franja en polígono; si
    la capa es de líneas, el caso se sustituye por una distancia menor de 1 m con el texto de
    distancia)."""
    assert_node_tests_pass("H408 CA3:", tmp_path)


def test_ca4_lejos_de_cualquier_via(tmp_path: Path) -> None:
    """CA4. Dada una posición a más de 100 m de toda vía pero dentro del ámbito, cuando llega,
    entonces se muestra «Estás lejos de cualquier vía pecuaria del mapa.»."""
    assert_node_tests_pass("H408 CA4:", tmp_path)


def test_ca5_fuera_del_ambito(tmp_path: Path) -> None:
    """CA5. Dada una posición fuera del bbox de todos los municipios con datos (más 500 m),
    cuando llega, entonces se muestra «Estás fuera de la zona con datos del visor.» y no se
    calcula distancia."""
    assert_node_tests_pass("H408 CA5:", tmp_path)


def test_ca6_permiso_denegado(tmp_path: Path) -> None:
    """CA6. Dado que el navegador devuelve error de permiso denegado, cuando ocurre, entonces se
    muestra el mensaje de permiso, no hay excepción ni alerta del navegador, el modo queda
    desactivado y se puede volver a pulsar «Recorrer»."""
    assert_node_tests_pass("H408 CA6:", tmp_path, minimum=2)


def test_ca7_sin_geolocalizacion(tmp_path: Path) -> None:
    """CA7. Dado un navegador sin `navigator.geolocation`, cuando se carga el visor, entonces el
    botón se muestra desactivado (o se muestra el mensaje de «no permite obtener la ubicación» al
    pulsar) y no hay error en consola."""
    assert_node_tests_pass("H408 CA7:", tmp_path)


def test_ca8_errores_de_posicion_no_disponible_y_tiempo(tmp_path: Path) -> None:
    """CA8. Dados los errores de posición no disponible y tiempo agotado, cuando ocurren,
    entonces se muestra un mensaje legible y el seguimiento continúa (o se puede reintentar), sin
    excepciones."""
    assert_node_tests_pass("H408 CA8:", tmp_path)


def test_ca9_dejar_de_recorrer(tmp_path: Path) -> None:
    """CA9. Dado el modo activo, cuando se pulsa «Dejar de recorrer», entonces se llama a
    `clearWatch` con el id recibido, desaparecen el punto, el círculo y el mensaje, y no se
    procesan más posiciones."""
    assert_node_tests_pass("H408 CA9:", tmp_path)


def test_ca10_punto_circulo_y_precision(tmp_path: Path) -> None:
    """CA10. Dada una posición con precisión de 20 m, cuando llega, entonces el mapa dibuja un
    punto en la posición y un círculo de 20 m de radio; con precisión mayor de 50 m el mensaje
    lleva «Precisión baja (±{n} m)». El mapa no se recentra por sí solo si el usuario ha movido
    el mapa a mano."""
    assert_node_tests_pass("H408 CA10:", tmp_path)


def test_ca11_la_posicion_no_sale_del_navegador(tmp_path: Path) -> None:
    """CA11. Dado el modo activo con varias posiciones sucesivas, cuando se prueba con espías
    sobre `fetch`, `XMLHttpRequest`, `navigator.sendBeacon`, `localStorage`, `sessionStorage`,
    `history.pushState/replaceState` y `document.cookie`, entonces ninguno recibe coordenadas
    (ni ninguna llamada nueva durante el modo), el enlace `?municipio=&tramo=` no cambia y no se
    escribe ni la posición ni la distancia en el DOM fuera del mensaje y el mapa."""
    assert_node_tests_pass("H408 CA11:", tmp_path, minimum=2)


def test_ca12_calculo_de_distancia_puro(tmp_path: Path) -> None:
    """CA12. Dado el cálculo de distancia, cuando se prueba como función pura con fixtures de
    coordenadas conocidas (sin red), entonces da la distancia esperada con tolerancia de 1 m para
    punto-línea, punto-polígono (dentro y fuera) y para polígonos con huecos y multipolígonos; y
    no se propone ninguna vía si la capa está vacía (mensaje de «lejos»)."""
    assert_node_tests_pass("H408 CA12:", tmp_path)


def test_ca13_solo_vias_pecuarias(tmp_path: Path) -> None:
    """CA13. Dado el visor ya con camino actual, indicios o candidatos cargados, cuando se activa
    el modo, entonces la distancia se calcula solo sobre las vías pecuarias (nunca sobre otros
    trazados) y los datos de las otras capas no se consultan."""
    assert_node_tests_pass("H408 CA13:", tmp_path)


def test_ca14_ni_datos_ni_csp_cambian(tmp_path: Path) -> None:
    """CA14. Dado el sitio completo, cuando se ejecutan los tests, entonces no cambia ningún
    fichero de `site/datos/` y la política de contenido (CSP) del `index.html`, si la hay, no se
    relaja ni se añade ninguna URL o `connect-src` nuevo."""
    assert_node_tests_pass("H408 CA14:", tmp_path)
    cambios = subprocess.run(
        ["git", "status", "--porcelain", "--", "site/datos"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    ).stdout
    assert cambios.strip() == ""
    html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    assert not re.search(r"Content-Security-Policy|connect-src", html, re.IGNORECASE)


@pytest.mark.skip(reason="CA15 es manual (móvil real), fuera de CI: el resultado se anota en la PR")
def test_ca15_integracion_manual_en_movil_real() -> None:
    """CA15 [integración manual, fuera de CI]. Dado el móvil real, cuando se recorre una vía,
    entonces la posición se actualiza al caminar. Se anota el resultado en la PR; no bloquea la
    fusión."""

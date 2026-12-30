"""Historia #405: ficha de la vía en el visor (municipios, longitud, anchura, ver entera).

La lógica se prueba con los tests de módulo de `tests/site/visor.test.mjs` (prefijo «H405 CAn»).
La comprobación visual del CA11 (móvil y escritorio, con capturas) es manual y no bloquea la fusión.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.site.nodo import SITE, assert_node_tests_pass

pytestmark = pytest.mark.acceptance


def test_ca1_ficha_con_nombre_tipo_municipios_y_longitud(tmp_path: Path) -> None:
    """CA1. Dado `vias.json` cargado y un trozo de la vía `vp-2801301` pulsado en el mapa, cuando
    se abre la ficha, entonces muestra el nombre y tipo de la vía, «Recorre: …» con los nombres de
    los municipios de `municipios` (Colmenar de Oreja y el otro, en orden del índice), y la longitud
    `longitud_idem_m` con el texto de longitud (fixture; sin red)."""
    assert_node_tests_pass("H405 CA1:", tmp_path, minimum=2)


def test_ca2_la_astilla_no_aporta_municipio(tmp_path: Path) -> None:
    """CA2. Dado un trozo marcado `astilla: true`, cuando se calcula la lista de municipios,
    entonces el municipio de la astilla no aparece (sale solo de `municipios`)."""
    assert_node_tests_pass("H405 CA2:", tmp_path)


def test_ca3_aviso_de_continuacion_bajo_el_umbral(tmp_path: Path) -> None:
    """CA3. Dada una vía con `parte_en_ambito` menor que el umbral, cuando se abre su ficha,
    entonces aparece el aviso «continúa fuera de la zona con datos» con el porcentaje; con
    `parte_en_ambito` = 1 no aparece."""
    assert_node_tests_pass("H405 CA3:", tmp_path)


def test_ca4_anchura_sin_dato_competencia_y_aviso(tmp_path: Path) -> None:
    """CA4. Dada cualquier vía, cuando se abre su ficha, entonces la línea de anchura dice «sin
    dato» y el texto de competencia y el aviso de cartografía informativa están presentes; ningún
    texto menciona fincas, propietarios ni cortes."""
    assert_node_tests_pass("H405 CA4:", tmp_path)


def test_ca5_ver_entera_resalta_y_encuadra_la_union(tmp_path: Path) -> None:
    """CA5. Dada una vía con trozos en dos municipios, cuando se pulsa «Ver entera», entonces el
    mapa encuadra la unión de las geometrías de todos sus trozos no astilla (también los de un
    municipio no elegido; las vías pecuarias ya están cargadas) y la vía queda resaltada; el
    municipio elegido no cambia ni se pide ninguna capa por zona nueva."""
    assert_node_tests_pass("H405 CA5:", tmp_path, minimum=2)


def test_ca6_enlace_con_municipio_y_tramo(tmp_path: Path) -> None:
    """CA6. Dado el enlace `?municipio=28043&tramo=<id de feature>` (#185), cuando se abre el
    visor, entonces se selecciona ese trozo y se abre su ficha de vía como en CA1; el enlace que
    se escribe sigue siendo `municipio` + `tramo` con el id del trozo (sin ids `vp-`), y los
    enlaces antiguos siguen valiendo."""
    assert_node_tests_pass("H405 CA6:", tmp_path)


def test_ca7_sin_vias_json_la_ficha_del_trazado_con_aviso(tmp_path: Path) -> None:
    """CA7. Dado que `vias.json` no carga (404, JSON roto o `metodo` distinto de
    `via_por_cd_vp@1`), cuando se pulsa un trozo, entonces se abre la ficha actual del trazado
    (título, fuente, nombre) con un mensaje de que la ficha de la vía no está disponible; sin
    excepciones ni pantalla en blanco."""
    assert_node_tests_pass("H405 CA7:", tmp_path, minimum=2)


def test_ca8_trozo_ausente_de_vias_json(tmp_path: Path) -> None:
    """CA8. Dado un trozo cuyo (municipio, id) no está en ningún `trozos[]` de `vias.json`,
    cuando se pulsa, entonces se abre la ficha actual sin error."""
    assert_node_tests_pass("H405 CA8:", tmp_path)


def test_ca9_otra_ficha_o_cerrar_quita_el_resaltado(tmp_path: Path) -> None:
    """CA9. Dada la ficha de vía abierta, cuando se pulsa un trozo de otra vía o se cierra,
    entonces se actualiza o desaparece y «Ver entera» deja de resaltar la anterior."""
    assert_node_tests_pass("H405 CA9:", tmp_path)


def test_ca10_no_cambia_datos_ni_csp_y_textos_de_config(tmp_path: Path) -> None:
    """CA10. Dado el sitio completo, cuando se ejecutan los tests, entonces no cambia ningún
    fichero de `site/datos/`, la CSP del `index.html` no se relaja, y los textos nuevos salen de
    `config.js`, no del dato (salvo el aviso de la raíz de `vias.json`)."""
    assert_node_tests_pass("H405 CA10:", tmp_path)
    config = (SITE / "config.js").read_text(encoding="utf-8")
    assert (
        "Las vías pecuarias son bienes de dominio público de las comunidades autónomas; "
        "en Madrid, de la Comunidad de Madrid."
    ) in config
    assert re.search(r"umbralContinuacion:\s*0\.98", config)
    html = (SITE / "index.html").read_text(encoding="utf-8")
    assert "unsafe-inline" not in html and "unsafe-eval" not in html
    # El visor solo lee `vias.json`; ningún módulo lo escribe ni lo pide a otro sitio.
    controlador = (SITE / "controlador.js").read_text(encoding="utf-8")
    assert controlador.count("config.fichaVia.ruta") == 1


@pytest.mark.skip(reason="CA11 es una revisión visual manual del diseñador (capturas)")
def test_ca11_revision_visual_manual() -> None:
    """CA11 [integración manual]. Dada una captura del visor en móvil y escritorio con la ficha
    abierta, cuando la revisa el diseñador, entonces el panel es legible, «Ver entera» tiene 44 px
    mínimo y no tapa el mapa en móvil."""

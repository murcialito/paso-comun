"""Historia #413: GPX descargable de la vía pecuaria entera, generado en el navegador.

La lógica se prueba con los tests de módulo de `tests/site/visor.test.mjs` (prefijo «H413 CAn»).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.site.nodo import SITE, assert_node_tests_pass

pytestmark = pytest.mark.acceptance


def test_ca1_un_gpx_con_una_trk_y_un_trkseg_por_anillo_en_orden(tmp_path: Path) -> None:
    """CA1. Dado una ficha de vía (`tipo: "via"`) cuyos trozos no astilla están en varios
    municipios, cuando pulso «Descargar GPX de la vía entera», entonces se entrega un único GPX 1.1
    con una sola `trk` con el nombre de la vía y un `trkseg` por cada anillo de cada trozo no
    astilla, en el orden determinista descrito (municipios de `via.municipios`, después `id`), con
    las coordenadas tal cual están publicadas, sin unirlas, simplificarlas ni añadir puntos."""
    assert_node_tests_pass("H413 CA1:", tmp_path, minimum=2)


def test_ca2_aviso_fecha_y_procedencia_por_municipio(tmp_path: Path) -> None:
    """CA2. Dado ese GPX, entonces `metadata` y `trk` llevan el aviso aprobado (`GPX_AVISO`), la
    fecha de generación y, por cada municipio que aporta trozos, fuente, licencia y atribución de
    su `.procedencia.json` (las líneas idénticas no se repiten). Si el `.procedencia.json` de algún
    municipio que aporta trozos falta, no es legible o no es `publicable`, el botón no se
    muestra."""
    assert_node_tests_pass("H413 CA2:", tmp_path)


def test_ca3_continuacion_solo_bajo_el_umbral(tmp_path: Path) -> None:
    """CA3. Dado una vía con `parte_en_ambito` por debajo de `config.fichaVia.umbralContinuacion`,
    cuando se genera el GPX, entonces solo lleva los trozos publicados, la descripción de la `trk`
    incluye el texto aprobado de continuación (con el porcentaje) y la ficha sigue mostrándolo como
    hoy. Una vía que cabe entera no lleva ese texto."""
    assert_node_tests_pass("H413 CA3:", tmp_path)


def test_ca4_garantias_de_412(tmp_path: Path) -> None:
    """CA4. Dado cualquier caso, entonces se cumplen las garantías de #412: lista blanca de
    propiedades (error de código cerrado y mensaje genérico, sin repetir el valor), nombre de
    fichero seguro `paso-comun_vias_pecuarias_via_<id>.gpx`, XML escapado, salida idéntica byte a
    byte para la misma entrada y fecha, sin reloj ni red dentro de `gpx.js`."""
    assert_node_tests_pass("H413 CA4:", tmp_path)
    codigo = (SITE / "gpx.js").read_text(encoding="utf-8")
    assert not re.search(r"\bfetch\s*\(|XMLHttpRequest|sendBeacon|\bdocument\b|\bwindow\b", codigo)


def test_ca5_sin_fichero_parcial(tmp_path: Path) -> None:
    """CA5. Dado una vía con un trozo no astilla cuyo feature no está cargado (o con geometría no
    válida), cuando pulso el botón, entonces no se entrega un fichero parcial: se muestra el
    mensaje genérico de fallo del GPX y no se descarga nada."""
    assert_node_tests_pass("H413 CA5:", tmp_path)


def test_ca6_dos_botones_distintos_en_la_ficha_de_via(tmp_path: Path) -> None:
    """CA6. Dado la ficha de un trozo de vía (`tipo: "via"`), entonces hay dos botones distintos
    y sin ambigüedad: «Descargar GPX» y «Descargar GPX de la vía entera». En una ficha sin vía
    (`tipo: "trazado"`) solo el primero. Las fichas de otras capas no cambian."""
    assert_node_tests_pass("H413 CA6:", tmp_path, minimum=2)


def test_ca7_tests_y_validaciones_compartidas(tmp_path: Path) -> None:
    """CA7. Dado cada criterio anterior, entonces tiene su test en `tests/site/visor.test.mjs` y su
    test de aceptación en `tests/acceptance/test_historia_413.py`. El GPX de la vía y el de un
    tramo comparten las validaciones (no se duplican)."""
    assert_node_tests_pass("H413 CA7:", tmp_path)

"""Historia #406: vías pecuarias de todos los municipios siempre cargadas en el visor.

La lógica del controlador se prueba con los tests de módulo de `tests/site/visor.test.mjs`
(prefijo «H406 CAn»), con fixtures sintéticas de índice y de capas.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tests.site.nodo import assert_node_tests_pass

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]


def test_ca1_se_cargan_todas_las_vias_al_iniciar_y_una_vez(tmp_path: Path) -> None:
    """CA1. Dado el índice con varios municipios con `vias_pecuarias`, cuando se inicia el visor
    (con o sin `?municipio=`), entonces se cargan y dibujan las vías de todos los municipios que
    la tienen, antes de elegir ninguno, y una vez."""
    assert_node_tests_pass("H406 CA1", tmp_path)


def test_ca2_cambiar_de_municipio_no_toca_las_vias(tmp_path: Path) -> None:
    """CA2. Dado un municipio elegido, cuando se elige otro municipio o se vuelve a la vista de
    España, entonces las vías pecuarias no se quitan ni se vuelven a pedir; se quitan y recargan
    solo las demás capas por municipio (camino actual, montes, cauces, indicios, candidatos)."""
    assert_node_tests_pass("H406 CA2", tmp_path)


def test_ca3_via_continua_en_la_linde(tmp_path: Path) -> None:
    """CA3. Dada una vía que cruza una linde, cuando se mira el mapa con cualquiera de los dos
    municipios elegidos (o ninguno), entonces se dibuja continua a ambos lados, sin hueco en la
    linde."""
    assert_node_tests_pass("H406 CA3", tmp_path)


def test_ca4_ficha_igual_con_el_municipio_como_dato(tmp_path: Path) -> None:
    """CA4. Dado un tramo de vía en el mapa, cuando se pulsa, entonces la ficha es la misma de
    hoy (título, fuente, nombre, atribución) y el municipio queda como dato del tramo (el `ine`
    del fichero del que viene) disponible para el modelo de la ficha, sin mostrar ningún dato
    nuevo en pantalla."""
    assert_node_tests_pass("H406 CA4", tmp_path)


def test_ca5_interruptor_recuento_y_atribucion(tmp_path: Path) -> None:
    """CA5. Dado el interruptor de la capa de vías pecuarias, cuando se apaga y se enciende,
    entonces actúa sobre todas las vías cargadas; el recuento de la capa es el total de los
    municipios cargados y las atribuciones siguen la regla actual (solo si la capa está cargada
    y activa)."""
    assert_node_tests_pass("H406 CA5", tmp_path)


def test_ca6_fallo_parcial_legible(tmp_path: Path) -> None:
    """CA6. Dado que falla la carga de la capa de uno de los municipios, cuando termina la
    carga, entonces se muestran las demás vías, se avisa con `mensajeErrorCapa` nombrando el
    municipio y la capa queda en estado de error parcial legible; no se oculta el fallo."""
    assert_node_tests_pass("H406 CA6", tmp_path)


def test_ca7_enlace_con_municipio_y_tramo(tmp_path: Path) -> None:
    """CA7. Dado `?municipio=28043&tramo=<id>`, cuando se abre el enlace, entonces sigue
    abriendo ese municipio y ese tramo, con las vías ya cargadas (regresión de #185)."""
    assert_node_tests_pass("H406 CA7", tmp_path)


def test_ca8_no_cambia_ningun_fichero_publicado() -> None:
    """CA8. Dados los ficheros de `site/datos/`, cuando se ejecutan los tests, entonces no cambia
    ningún fichero publicado ni el índice."""
    cambiados = subprocess.run(
        ["git", "status", "--porcelain", "--", "site/datos"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert cambiados == "", cambiados
    # Y el cambio no necesita tocar el índice: ya lista `vias_pecuarias` y el bbox por municipio.
    indice = json.loads((ROOT / "site/datos/indice.json").read_text(encoding="utf-8"))
    con_vias = [m["ine"] for m in indice["municipios"] if "vias_pecuarias" in m["capas"]]
    assert len(con_vias) >= 2

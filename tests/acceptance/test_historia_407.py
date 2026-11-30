"""Historia #407: camino actual e indicios por zona en el visor (elegido y vecinos).

La lógica del controlador se prueba con los tests de módulo de `tests/site/visor.test.mjs`
(prefijo «H407 CAn»), con un índice sintético de cuatro municipios en fila.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tests.site.nodo import assert_node_tests_pass

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]


def test_ca1_se_carga_el_elegido_y_los_vecinos_del_encuadre(tmp_path: Path) -> None:
    """CA1. Dado un municipio elegido, cuando se carga, entonces se cargan sus capas
    `camino_actual` y de indicios y, además, las de los municipios cuyo `bbox` interseca el
    encuadre visible del mapa (ampliado un margen fijo, p. ej. 10 %), y solo esas."""
    assert_node_tests_pass("H407 CA1", tmp_path)


def test_ca2_municipio_nuevo_se_carga_una_vez_con_el_movimiento_parado(tmp_path: Path) -> None:
    """CA2. Dado el mapa con municipios cargados, cuando la persona desplaza o acerca la vista y
    entra un municipio nuevo (por `bbox`), entonces se carga su camino actual e indicios una sola
    vez (con el movimiento ya parado, no en cada evento) y se dibuja continuo con los ya
    cargados."""
    assert_node_tests_pass("H407 CA2", tmp_path)


def test_ca3_no_se_repite_ni_se_queda_a_medias(tmp_path: Path) -> None:
    """CA3. Dado un municipio ya cargado, cuando sigue o vuelve a entrar en pantalla, entonces no
    se vuelve a pedir; ninguna carga se repite ni se queda a medias si se elige otro municipio
    durante la carga (se anula la anterior, como hoy con `estado.peticion`)."""
    assert_node_tests_pass("H407 CA3", tmp_path)


def test_ca4_se_libera_lo_que_sale_de_pantalla_y_esta_lejos(tmp_path: Path) -> None:
    """CA4. Dado un municipio que sale de pantalla, cuando está lejos del municipio elegido,
    entonces su carga puede liberarse; el municipio elegido y los vecinos visibles no se quitan
    nunca."""
    assert_node_tests_pass("H407 CA4", tmp_path)


def test_ca5_ficha_con_el_municipio_de_origen_y_recuento_de_lo_cargado(tmp_path: Path) -> None:
    """CA5. Dado un tramo o indicio de cualquier municipio cargado, cuando se pulsa, entonces la
    ficha es la de hoy y lleva el `ine` del municipio de origen como dato; el recuento de cada
    capa es el de lo cargado y se actualiza al cargar."""
    assert_node_tests_pass("H407 CA5", tmp_path)


def test_ca6_enlace_con_un_unico_municipio(tmp_path: Path) -> None:
    """CA6. Dado `?municipio=28043&tramo=<id>`, cuando se abre el enlace, entonces se abre el
    municipio y el tramo como hoy (regresión de #185); el enlace sigue señalando un único
    municipio (el elegido) aunque se hayan cargado vecinos."""
    assert_node_tests_pass("H407 CA6", tmp_path)
    assert_node_tests_pass("H185 CA4", tmp_path)


def test_ca7_fallo_parcial_legible_y_reintento(tmp_path: Path) -> None:
    """CA7. Dado que falla la carga de una capa de un municipio, cuando termina, entonces se
    dibujan las demás y se avisa con `mensajeErrorCapa` nombrando municipio y capa; el fallo se
    reintenta si ese municipio vuelve a entrar en pantalla."""
    assert_node_tests_pass("H407 CA7", tmp_path)


def test_ca8_el_elegido_se_resalta_y_no_se_oculta_ningun_vecino(tmp_path: Path) -> None:
    """CA8. Dado el filtro por municipio de la capa (el municipio elegido), cuando se elige,
    entonces el municipio elegido se resalta y el resto se ve sin resaltar; no se oculta ningún
    tramo vecino."""
    assert_node_tests_pass("H407 CA8", tmp_path)


def test_ca9_no_cambia_ningun_fichero_publicado() -> None:
    """CA9. Dados los ficheros de `site/datos/`, cuando se ejecutan los tests, entonces no
    cambia ningún fichero publicado ni el índice."""
    cambiados = subprocess.run(
        ["git", "status", "--porcelain", "--", "site/datos"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert cambiados == "", cambiados
    # El cambio no necesita tocar el índice: ya trae el `bbox` de cada municipio.
    indice = json.loads((ROOT / "site/datos/indice.json").read_text(encoding="utf-8"))
    assert all(len(m["bbox"]) == 4 for m in indice["municipios"])

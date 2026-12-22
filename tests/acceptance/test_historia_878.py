"""Historia #878: límites de carga de las capas por zona al alejar el mapa.

La lógica se prueba con los tests de módulo de `tests/site/visor.test.mjs` (prefijo «H878 CAn»).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from tests.site.nodo import assert_node_tests_pass

pytestmark = pytest.mark.acceptance

VIAS_865 = ("site/datos/vias.json", "site/datos/vias.json.procedencia.json")

ROOT = Path(__file__).resolve().parents[2]


def test_ca1_bajo_el_zoom_minimo_no_se_piden_vecinos(tmp_path: Path) -> None:
    """CA1. Dado un municipio elegido, cuando el zoom es inferior a `CONFIG.zona.zoomMinimo`,
    entonces no se pide ningún fichero nuevo de capas por zona de municipios que no sea el
    elegido, y las ya cargadas se conservan."""
    assert_node_tests_pass("H878 CA1", tmp_path)


def test_ca2_tope_de_municipios_el_elegido_y_los_mas_cercanos(tmp_path: Path) -> None:
    """CA2. Dado un encuadre que corta más de `CONFIG.zona.maxMunicipios` municipios, cuando
    termina el movimiento, entonces se cargan como mucho ese número, el elegido primero y luego
    los más cercanos al centro del encuadre."""
    assert_node_tests_pass("H878 CA2", tmp_path)


def test_ca3_capa_apagada_no_se_descarga(tmp_path: Path) -> None:
    """CA3. Dada una capa por zona apagada, cuando se mueve o aleja el mapa, entonces no se
    descarga; al encenderla se carga lo que corresponda al encuadre actual."""
    assert_node_tests_pass("H878 CA3", tmp_path)


def test_ca4_aviso_neutro_con_zoom_bajo(tmp_path: Path) -> None:
    """CA4. Dado un zoom bajo el mínimo con la capa `camino_actual` encendida, cuando se aleja,
    entonces se ve un aviso neutro junto al control de la capa y el municipio elegido sigue
    dibujado. El texto no menciona fincas, propietarios ni cortes."""
    assert_node_tests_pass("H878 CA4", tmp_path)


def test_ca5_se_reintenta_al_volver_a_acercar(tmp_path: Path) -> None:
    """CA5. Dado un fallo de carga o un municipio fuera del tope, cuando se vuelve a acercar,
    entonces se reintenta como hoy (#407); los mensajes de error no cambian."""
    assert_node_tests_pass("H878 CA5", tmp_path)


def test_ca6_no_cambia_ningun_fichero_publicado() -> None:
    """CA6. Ningún fichero publicado cambia (cero diferencias en `site/datos/`)."""
    base = subprocess.run(
        ["git", "merge-base", "HEAD", "origin/main"], cwd=ROOT, capture_output=True, text=True
    )
    if base.returncode != 0:
        pytest.skip("sin origin/main para comparar")
    diff = subprocess.run(
        ["git", "diff", "--name-only", base.stdout.strip(), "--", "site/datos"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    # #865 CA10 añade `longitud_eje_m` a vias.json a propósito: no cuenta aquí.
    assert [f for f in diff.stdout.split() if f not in VIAS_865] == []


def test_ca7_alejar_con_7_y_14_municipios_respeta_el_tope(tmp_path: Path) -> None:
    """CA7. Test del visor que cuenta las peticiones al alejar a la vista del ámbito con 7 y con
    14 municipios simulados: el número de ficheros por zona pedidos no supera el tope."""
    assert_node_tests_pass("H878 CA7", tmp_path)

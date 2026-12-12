"""Historia #411: modo recorrer — no se resalta la franja oficial en zonas urbanizadas.

La lógica se prueba con los tests de módulo de `tests/site/visor.test.mjs` (prefijo «H411 CAn»),
con dobles del mapa, la vista y la geolocalización. Sin Python de producción.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.site.nodo import assert_node_tests_pass

pytestmark = pytest.mark.acceptance


def test_ca1_zona_excluida_no_se_destaca_y_el_resalte_se_recorta(tmp_path: Path) -> None:
    """CA1. Dada una posición cuyo punto más próximo de la franja de una vía cae dentro de un
    polígono de planeamiento `urbano`, `urbanizable` o `parcelacion_catalogada`, cuando se evalúa en
    modo recorrer, entonces esa vía no se devuelve como más cercana, no se destaca y se muestra el
    texto aprobado; si hay otra vía fuera de zona se elige esa. Corrección del fundador: las partes
    de la franja en esas zonas no se resaltan (el resalte se recorta)."""
    assert_node_tests_pass("H411 CA1:", tmp_path, minimum=4)


def test_ca2_no_urbanizable_o_fuera_de_poligono_como_antes(tmp_path: Path) -> None:
    """CA2. Dado un punto en `no_urbanizable`, o fuera de todo polígono con la capa cargada,
    entonces se comporta exactamente como en #408 y #409."""
    assert_node_tests_pass("H411 CA2:", tmp_path)


def test_ca3_huecos_y_multipoligonos(tmp_path: Path) -> None:
    """CA3. Dado un polígono con huecos o un MultiPolygon, entonces un punto en el hueco no cuenta
    como dentro (par-impar sobre todos los anillos)."""
    assert_node_tests_pass("H411 CA3:", tmp_path)


def test_ca4_sin_planeamiento_no_se_excluye(tmp_path: Path) -> None:
    """CA4. Dada la capa de planeamiento sin cargar, sin fichero del municipio o con geometría no
    utilizable, entonces no se excluye nada, no falla y no se muestra el texto de exclusión."""
    assert_node_tests_pass("H411 CA4:", tmp_path)


def test_ca5_texto_aprobado(tmp_path: Path) -> None:
    """CA5. Dado el texto, entonces coincide exactamente con el aprobado, lleva su visto bueno
    (2026-12-12), no contiene palabras vetadas y se muestra en el panel sin insistir."""
    assert_node_tests_pass("H411 CA5:", tmp_path)


def test_ca6_dejar_de_recorrer_no_deja_resalte_ni_texto(tmp_path: Path) -> None:
    """CA6. Dado «Dejar de recorrer» o un error de permiso, entonces no queda resalte ni texto de
    exclusión, y la capa de planeamiento recupera su estado previo (nunca se toca)."""
    assert_node_tests_pass("H411 CA6:", tmp_path)


def test_ca7_sin_red_ni_almacenamiento(tmp_path: Path) -> None:
    """CA7. Dado el modo activo, con espías sobre red y almacenamiento, entonces la exclusión no
    añade peticiones, escrituras en `localStorage` o cookies, ni cambios en el enlace; la CSP no se
    relaja."""
    assert_node_tests_pass("H411 CA7:", tmp_path)


def test_ca8_capa_normal_sin_cambios(tmp_path: Path) -> None:
    """CA8. Dada la capa normal del mapa (modo recorrer inactivo), entonces los estilos y las
    geometrías de `vias_pecuarias` y `planeamiento` son idénticos a los de antes."""
    assert_node_tests_pass("H411 CA8:", tmp_path)

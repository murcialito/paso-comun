"""Historia #412: GPX descargable de un tramo, generado en el navegador.

La lógica se prueba con los tests de módulo de `tests/site/visor.test.mjs` (prefijo «H412 CAn»).
La comprobación visual del CA7 (teclado y móvil, con capturas) es manual y no bloquea la fusión.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from parcel_intel.adapters.kit_campo.formats import CREATOR, KIT_NOTICE
from tests.site.nodo import SITE, assert_node_tests_pass

pytestmark = pytest.mark.acceptance


def test_ca1_boton_descarga_gpx_11_sin_red_nueva(tmp_path: Path) -> None:
    """CA1. Dado un tramo de una capa publicada (vía pecuaria, camino actual, indicio o tramo a
    verificar) seleccionado en el visor, cuando pulso «Descargar GPX», entonces se descarga un
    fichero GPX 1.1 válido con sus líneas (`trk`/`trkseg`/`trkpt`, EPSG:4326), generado en el
    navegador sin ninguna petición de red nueva."""
    assert_node_tests_pass("H412 (CA1|unidad):", tmp_path, minimum=2)
    codigo = (SITE / "gpx.js").read_text(encoding="utf-8")
    assert not re.search(r"\bfetch\s*\(|XMLHttpRequest|sendBeacon|\bdocument\b|\bwindow\b", codigo)


def test_ca2_metadata_con_aviso_y_procedencia(tmp_path: Path) -> None:
    """CA2. Dado ese GPX, entonces `metadata` lleva nombre, creador «Paso Común», el aviso
    literal «no es un dictamen ni un deslinde» (`KIT_NOTICE`), la fecha de generación y, por cada
    capa incluida, su fuente, licencia y atribución tomadas del `.procedencia.json` ya cargado."""
    assert_node_tests_pass("H412 CA2:", tmp_path)
    codigo = (SITE / "gpx.js").read_text(encoding="utf-8")
    assert f'"{KIT_NOTICE}"' in codigo
    assert f'"{CREATOR}"' in codigo
    assert KIT_NOTICE in (SITE / "config.js").read_text(encoding="utf-8")


def test_ca3_propiedad_fuera_de_lista_o_titularidad_no_genera(tmp_path: Path) -> None:
    """CA3. Dado un tramo con una propiedad fuera de la lista blanca de su capa, o con algo de
    titularidad o referencia catastral, cuando se intenta generar, entonces no se genera nada y el
    visor muestra un fallo genérico (sin repetir el valor)."""
    assert_node_tests_pass("H412 CA3:", tmp_path)


def test_ca4_capa_no_redistribuible_o_sin_procedencia_sin_boton(tmp_path: Path) -> None:
    """CA4. Dada una capa no redistribuible o sin procedencia, entonces el botón no aparece para
    ese tramo."""
    assert_node_tests_pass("H412 CA4:", tmp_path)


def test_ca5_multilinea_y_geometria_vacia(tmp_path: Path) -> None:
    """CA5. Dado un tramo multilínea o con geometría vacía, entonces se genera un `trkseg` por
    línea; con geometría vacía no se descarga nada y se avisa."""
    assert_node_tests_pass("H412 CA5:", tmp_path)


def test_ca6_nombre_de_fichero_seguro_y_xml_escapado(tmp_path: Path) -> None:
    """CA6. El nombre del fichero sale de datos seguros (capa, municipio, id público del tramo) y
    el XML escapa todo texto; un nombre con caracteres especiales no rompe el GPX."""
    assert_node_tests_pass("H412 CA6:", tmp_path)


def test_ca7_boton_accesible_con_el_aviso_a_la_vista(tmp_path: Path) -> None:
    """CA7. El botón es accesible por teclado y en móvil (objetivo táctil suficiente), con el
    aviso a la vista junto al botón; se comprueba en el navegador con capturas."""
    assert_node_tests_pass("H412 CA7:", tmp_path)
    css = (SITE / "estilo.css").read_text(encoding="utf-8")
    assert ".pc-ficha__gpx" in css
    assert "min-height: var(--tap)" in css  # el objetivo táctil de `.pc-boton`


def test_ca8_misma_salida_byte_a_byte(tmp_path: Path) -> None:
    """CA8. Con el mismo tramo, el GPX sale idéntico byte a byte salvo la fecha (que se inyecta
    para poder probarlo)."""
    assert_node_tests_pass("H412 CA8:", tmp_path)

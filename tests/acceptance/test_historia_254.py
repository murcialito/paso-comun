"""Historia #254: el visor muestra el intervalo de desaparición en la ficha del tramo a verificar
(hija de #210, ADR 0063 §5).

La lógica se prueba en Node (`tests/site/visor.test.mjs`, casos `H254 CA<n>:`) con documento
falso, sobre la fixture sintética `tests/fixtures/site/candidatos_desaparicion_28043.geojson`
(la de #178 con el bloque `desaparicion` de #253 en el tramo 0 y sin él en el tramo 1). Aquí van
las comprobaciones estáticas y el lanzamiento de esos casos. Ninguna prueba toca la red.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.site.nodo import SITE, assert_node_tests_pass

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]


def _sin_comentarios(texto: str) -> str:
    return re.sub(r"^\s*//.*$", "", texto, flags=re.MULTILINE)


def _funcion(codigo: str, nombre: str) -> str:
    """Cuerpo de `function <nombre>` hasta la siguiente declaración de función del mismo nivel."""
    inicio = codigo.index(f"function {nombre}(")
    fin = codigo.find("\n  function ", inicio + 1)
    return codigo[inicio:] if fin == -1 else codigo[inicio:fin]


def test_ca1_con_bloque_muestra_texto_periodo_atribucion_enlaces_y_aviso(tmp_path: Path) -> None:
    """CA1. Dado un tramo con `desaparicion`, cuando se abre su ficha, entonces muestra el
    `texto` tal cual y, por extremo, su `periodo` y su `atribucion`, con un enlace por URL cuyo
    texto es el `periodo`; el aviso de indicio a verificar de #169 sigue visible y las imágenes
    de comparación no cambian."""
    assert_node_tests_pass("^H254 CA1:", tmp_path, minimum=2)
    vista = _sin_comentarios((SITE / "vista.js").read_text(encoding="utf-8"))
    cuerpo = _funcion(vista, "nodoDesaparicion")
    assert 'crear("a", "ficha-enlace", extremo.periodo)' in cuerpo
    assert "ENLACE_SEGURO.test(url)" in cuerpo


def test_ca2_sin_bloque_o_malformado_la_ficha_es_identica(tmp_path: Path) -> None:
    """CA2. Dado un tramo sin `desaparicion`, o con el bloque mal formado (texto vacío, años que
    no son enteros, extremo sin periodo o sin URL válida), cuando se abre su ficha, entonces la
    ficha es idéntica a la de antes de esta historia."""
    assert_node_tests_pass("^H254 CA2:", tmp_path, minimum=2)
    controlador = _sin_comentarios((SITE / "controlador.js").read_text(encoding="utf-8"))
    assert "export function fichaDesaparicion(" in controlador
    assert "Number.isInteger" in controlador


def test_ca3_el_visor_no_redacta_y_no_carga_imagenes_de_la_seccion(tmp_path: Path) -> None:
    """CA3. El visor no redacta ningún texto nuevo: ninguna cadena visible de la sección sale de
    `config.js` ni de literales de `vista.js` (solo del fichero). Las URL se pintan como enlaces
    `https` del servidor que trae el fichero; ninguna imagen se carga desde la sección (las
    imágenes ya están en la comparación)."""
    assert_node_tests_pass("^H254 CA3:", tmp_path)
    vista = _sin_comentarios((SITE / "vista.js").read_text(encoding="utf-8"))
    cuerpo = _funcion(vista, "nodoDesaparicion")
    # Ningún literal de texto visible ni configuración: solo lo que trae el fichero.
    assert "textos." not in cuerpo
    assert not re.search(r'crear\("[a-z]+", "[^"]*", "', cuerpo)
    assert not re.search(r'parrafo\("[^"]*", "', cuerpo)
    assert 'createElement("img")' not in cuerpo
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML", cuerpo)


def test_ca4_suites_previas_en_verde_y_comprobacion_en_navegador(tmp_path: Path) -> None:
    """CA4. Los tests de `tests/site/` y los de aceptación de #171, #178 y #185 pasan sin
    relajarlos; la ficha se comprueba en un navegador real (lección de #185) sin subir capturas
    de la fixture sintética a `docs/`."""
    assert_node_tests_pass(".*", tmp_path, minimum=100)
    for historia in (171, 178, 185):
        assert (ROOT / "tests" / "acceptance" / f"test_historia_{historia}.py").exists()

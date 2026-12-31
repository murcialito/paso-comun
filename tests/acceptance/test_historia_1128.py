"""Aceptación de la historia #1128: la ficha de tramo en tres niveles."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest

from parcel_intel.domain.public_card import BANNED_WORDS
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE
from tests.site.encaje import buscar_chrome, medir_ficha
from tests.site.nodo import SITE, copiar_visor, run_node_tests

pytestmark = pytest.mark.acceptance


def _node(workdir: Path, ca: int) -> None:
    resultado = run_node_tests(f"H1128 CA{ca}:", workdir)
    assert resultado.returncode == 0 and resultado.failed == 0, resultado.output
    assert resultado.passed >= 1, resultado.output


def _texto(ruta: str) -> str:
    return (SITE / ruta).read_text(encoding="utf-8")


def test_ca1_nivel_uno(tmp_path: Path) -> None:
    """CA1 (nivel 1, a la vista). Dada la ficha de un tramo, cuando se abre, entonces se ven en
    este orden: título, aviso de km si lo trae, sellos (confianza en texto con su muestra, y
    «revisado» y «campo» cuando los hay), el texto publicado, los textos informativos si los hay,
    la invitación «¿Has pasado por aquí? Cuéntanos cómo está» destacada, «Ver cómo ha cambiado»
    si hay recorrido, y «Acercar» y «Copiar enlace». No hay tablas, imágenes ni listas
    desplegadas."""
    _node(tmp_path, 1)
    assert ".ficha-indicio > .pc-ficha__invitacion .pc-boton" in _texto("estilo.css")


def test_ca2_por_que(tmp_path: Path) -> None:
    """CA2 (nivel 2). Dado ese resumen, entonces hay un desplegable «Por qué lo marcamos»,
    cerrado al abrir la ficha, con lo que la ficha tenga de: aviso publicado completo, aviso de
    omisión, frase de herencia de la zona, planeamiento, intervalo de desaparición, frase de
    revisión, tabla de convergencia con su aviso e imágenes de comparación con el suyo. Ningún
    dato de los que hoy se muestran desaparece de la ficha."""
    _node(tmp_path, 2)


def test_ca3_nivel_tres(tmp_path: Path) -> None:
    """CA3 (nivel 3). Dada la ficha, entonces «Fuentes (n)» y «Cómo se ha calculado» van al
    final, plegados, después de «Por qué lo marcamos», con enlaces, licencias, fechas y
    atribuciones como hoy."""
    _node(tmp_path, 3)


def test_ca4_sin_cobertura(tmp_path: Path) -> None:
    """CA4. Dada una tabla con filas «Sin cobertura», entonces esas filas no ocupan fila propia y
    se resumen en una sola línea «Sin cobertura aquí: A, B, C.» con sus rótulos en el orden
    original. Las demás filas quedan igual. Con todas sin cobertura, se ve la línea y el aviso de
    la tabla. Una fila sin cobertura que trajera enlace o atribución se pinta como fila normal.
    «Sin cobertura» nunca se presenta como «No aparece»."""
    _node(tmp_path, 4)


def test_ca5_tramos_de_la_zona(tmp_path: Path) -> None:
    """CA5. Dado un indicio con varios tramos, entonces la lista y anterior/siguiente van en un
    bloque plegado «Tramos de esta zona (n)»; al cambiar de tramo desde él, la ficha nueva lo abre
    ya y el foco queda en la ficha."""
    _node(tmp_path, 5)


def test_ca6_aviso_corto(tmp_path: Path) -> None:
    """CA6. Dada la ficha, entonces al pie, fuera de la zona que se desplaza y sin plegarse, hay
    una sola línea: «Es una marca automática para comprobar, no un dictamen.». No se repite el
    aviso largo en el nivel 1. Si la ficha no está disponible (datos con forma no válida), se ve
    el aviso completo como hoy. Las atribuciones siguen visibles."""
    _node(tmp_path, 6)
    html = _texto("index.html")
    cuerpo = html.index('id="ficha-cuerpo"')
    linea = html.index('id="ficha-aviso-corto"')
    assert cuerpo < linea < html.index('id="ficha-atribucion"')
    assert 'id="ficha-cuerpo"></div>' in html  # la línea va fuera de la zona que se desplaza
    assert 'class="pc-avisos"' in html


def test_ca7_comparacion_en_la_ficha(tmp_path: Path) -> None:
    """CA7. Dada la comparación abierta desde la ficha, entonces la tarjeta del vuelo y la cortina
    funcionan dentro de la ficha como en #1126, también en móvil."""
    _node(tmp_path, 7)
    html = _texto("index.html")
    assert html.index('id="historia"') < html.index('id="ficha-cuerpo"')
    css = _texto("estilo.css")
    assert 'body[data-comparacion="abierta"] .pc-ficha__cuerpo' in css


# Tramo de prueba fijo, sin textos informativos y con todo lo que más ocupa en el primer nivel:
# texto largo, aviso de km, «Revisado por una persona» y «Ver cómo ha cambiado» (#1129, CA9).
TRAMO_CA8 = ("28091", "0000000000000001")
FICHERO_CA8 = Path(__file__).parent.parent / "fixtures/historia_1128/discrepancias_28091.geojson"


def test_ca8_movil_y_teclado(tmp_path: Path) -> None:
    """CA8. Dado un móvil de 375 px, entonces con la ficha ampliada el nivel 1 cabe sin desplazar
    en un tramo sin textos informativos, y los desplegables se manejan con teclado y lector de
    pantalla (`details`/`summary`)."""
    chrome = buscar_chrome()
    if chrome is None:
        assert not os.environ.get("CI"), "en CI hace falta Chrome para medir el encaje"
        pytest.skip("sin Chrome: define CHROME para medir el encaje")
    ine, tramo = TRAMO_CA8
    sustituir = {f"/datos/discrepancias/{ine}.geojson": FICHERO_CA8}
    medida = medir_ficha(chrome, ine, tramo, tmp_path / "perfil", sustituir)
    assert medida["ancho"] == 375 and medida["informativos"] == 0 and medida["scroll"] == 0
    assert medida["alto"] >= 44, "«Acercar» y «Copiar enlace» se ven"
    assert medida["sobra"] >= 0, f"los botones quedan cortados: {medida}"
    vista = _texto("vista.js")
    assert 'crear("details", `pc-detalle' in vista
    assert 'crear("summary", "pc-detalle__titulo"' in vista


def test_ca9_textos_y_otras_fichas(tmp_path: Path) -> None:
    """CA9. Dados los textos nuevos, entonces pasan las palabras vetadas de #1125 y no contienen
    referencias catastrales ni nombres de personas o parcelas. Las fichas de vía, trazado y relato
    no cambian."""
    copia = copiar_visor(tmp_path)
    guion = (
        'import { CONFIG, FICHA_NIVELES_TEXTOS_VALIDACION as m } from "./config.js";'
        "console.log(JSON.stringify([CONFIG.textos.fichaNiveles, m]));"
    )
    salida = subprocess.run(
        ["node", "--input-type=module", "-e", guion],
        capture_output=True,
        text=True,
        cwd=copia,
        check=True,
    ).stdout
    textos, marca = json.loads(salida)
    assert set(textos) == {"porQue", "tramosZona", "sinCoberturaAqui", "avisoCorto"}
    for cadena in textos.values():
        minusculas = cadena.lower()
        assert not any(palabra in minusculas for palabra in BANNED_WORDS), cadena
        assert not CADASTRAL_REFERENCE_RE.search(cadena), cadena
    huella = json.dumps(textos, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    assert marca["sha256"] == hashlib.sha256(huella.encode()).hexdigest()
    # Las fichas de vía, trazado y relato no llevan la línea corta ni los desplegables nuevos.
    _node(tmp_path / "otras", 6)

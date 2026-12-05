"""Historia #587: verificar la Gazeta de Madrid (colección histórica del BOE) para el piloto.

Verificación documental: sin red, sin código de producción. Comprueba la entrada de
`REGISTRY.md`, la tabla de recuentos y las fixtures de `tests/fixtures/gazeta_madrid/`.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
REGISTRO = RAIZ / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
FIXTURES = RAIZ / "tests" / "fixtures" / "gazeta_madrid"

TITULO = "### Gazeta de Madrid (colección histórica del BOE)"
MUNICIPIOS = {
    "28043": "Colmenar de Oreja",
    "28013": "Aranjuez",
    "28019": "Belmonte de Tajo",
    "28052": "Chinchón",
    "28157": "Valdelaguna",
    "28170": "Villaconejos",
    "28180": "Villarejo de Salvanés",
}
PROCEDENCIA_CLAVES = {"fuente", "url", "fecha_descarga", "licencia"}
RE_CATASTRO = re.compile(r"\b\d{7}[A-Z]{2}\d{4}[A-Z]\b")
RE_DNI_NIF = re.compile(r"\b\d{8}[A-Z]\b|\b[XYZ]\d{7}[A-Z]\b")
RE_NOMBRE = re.compile(r"\bD\.\s+[A-ZÁÉÍÓÚÑ]")
RAIZ_REGISTRO = "src/parcel_intel/sources/REGISTRY.md"


def _seccion() -> str:
    """Texto de la entrada de la Gazeta, desde su título hasta el siguiente encabezado."""
    texto = REGISTRO.read_text(encoding="utf-8")
    assert TITULO in texto, "falta la entrada «Gazeta de Madrid (colección histórica del BOE)»"
    tras = texto.split(TITULO, 1)[1]
    siguiente = re.search(r"\n#{2,3} ", tras)
    return tras[: siguiente.start()] if siguiente else tras


def _filas_tabla(seccion: str) -> dict[str, list[str]]:
    """Filas de la tabla de recuentos indexadas por INE, con sus celdas."""
    filas: dict[str, list[str]] = {}
    for linea in seccion.splitlines():
        if not linea.startswith("| "):
            continue
        celdas = [c.strip() for c in linea.strip().strip("|").split("|")]
        if celdas and celdas[0] in MUNICIPIOS:
            filas[celdas[0]] = celdas
    return filas


def test_ca1_entrada_con_canales_patrones_licencia_y_decision() -> None:
    """CA1. Dado el sitio de la colección histórica del BOE, cuando se consulta, entonces
    `REGISTRY.md` gana una entrada «Gazeta de Madrid (colección histórica del BOE)» con:
    canales consultados (y los ilegibles o con captcha, marcados como tales), URL del
    buscador y del patrón de documento, si admite texto completo y/o consulta por URL
    (parámetros observados), condiciones de reutilización (remisión a la sección BOE de
    #187, comprobando que la colección histórica no añade otras) y decisión propuesta con
    estado `confirmado`, `asumido` o `bloqueado` (probablemente «solo cita»)."""
    seccion = _seccion()
    assert "Canales consultados" in seccion
    assert "canal no legible" in seccion, "los canales ilegibles deben marcarse como tales"
    assert "captcha" in seccion.lower()
    assert "https://www.boe.es/buscar/gazeta.php" in seccion
    assert "https://www.boe.es/datos/pdfs/BOE//" in seccion, "falta el patrón de documento"
    assert "texto completo" in seccion.lower()
    assert "campo[n]" in seccion and "dato[n]" in seccion, "faltan los parámetros observados"
    assert "#187" in seccion, "debe remitir a la sección BOE de #187"
    assert "Decisión propuesta: solo cita documental" in seccion
    assert re.search(r"historia #587 — `(confirmado|asumido|bloqueado)`", seccion), (
        "el estado debe ser confirmado, asumido o bloqueado"
    )


def test_ca2_tabla_7x4_con_fecha_y_relevantes_o_sin_leer() -> None:
    """CA2. Dado cada uno de los 7 municipios y cada término («camino», «cañada», «vereda»,
    «deslinde»), cuando se busca, entonces `REGISTRY.md` lleva una tabla 7 × 4 con el nº de
    resultados y la fecha de la consulta; y, de los resultados relevantes (como máximo 3 por
    municipio), el identificador y la fecha del documento primario leído. Un resultado cuyo
    documento no se pudo leer consta como «sin leer», no como relevante. Si el buscador no
    permite contar resultados o limitar por municipio y término, la entrada lo dice y explica
    con qué consulta se hizo la tabla."""
    seccion = _seccion()
    assert "2026-12-05" in seccion, "falta la fecha de la consulta"
    filas = _filas_tabla(seccion)
    assert set(filas) == set(MUNICIPIOS), "la tabla debe tener los 7 municipios del piloto"
    celdas_ok = 0
    for ine, celdas in filas.items():
        # celdas: INE, municipio y los cuatro términos
        assert len(celdas) == 6, f"fila {ine} sin 4 términos"
        for valor in celdas[2:]:
            patron = r"[\d.]+( \(sin resultados\))?"
            assert re.fullmatch(patron, valor), f"celda no válida en {ine}: {valor}"
            celdas_ok += 1
    assert celdas_ok == 28, "la tabla debe tener 28 celdas"
    # Los candidatos no leídos figuran como «sin leer», nunca como relevantes.
    assert "sin leer" in seccion.lower()
    # La consulta se explica: frase exacta y dos campos DOC.
    assert "frase exacta" in seccion or "entre comillas" in seccion
    assert "campo[4]" in seccion and "campo[5]" in seccion


def test_ca3_fixtures_reducidas_con_procedencia() -> None:
    """CA3. Dadas las respuestas reales que sirvan de evidencia (una de búsqueda con
    resultados, una sin resultados y la cabecera de un documento leído), entonces se graban
    reducidas en `tests/fixtures/gazeta_madrid/` con su `.procedencia.json` (fuente, URL,
    fecha de descarga, licencia), sin nombres de personas ni sociedades ni referencias
    catastrales."""
    assert FIXTURES.is_dir(), "falta tests/fixtures/gazeta_madrid/"
    textos = sorted(FIXTURES.glob("*.txt"))
    assert len(textos) >= 3, "deben estar las tres evidencias (con resultados, sin, documentos)"
    for texto in textos:
        procedencia = texto.with_suffix(".procedencia.json")
        assert procedencia.is_file(), f"falta la procedencia de {texto.name}"
        datos = json.loads(procedencia.read_text(encoding="utf-8"))
        faltan = PROCEDENCIA_CLAVES - set(datos)
        assert not faltan, f"procedencia de {texto.name} sin {sorted(faltan)}"
    contenido = (FIXTURES / "busqueda_belmonte_deslinde_sin_resultados.txt").read_text(
        encoding="utf-8"
    )
    assert "No se han encontrado documentos" in contenido
    contenido = (FIXTURES / "busqueda_colmenar_camino_extracto.txt").read_text(encoding="utf-8")
    assert "Resultados 1 a 50 de 307" in contenido


def test_ca4_captcha_sesion_o_persona_consta_y_no_se_sortea() -> None:
    """CA4. Dado cualquier paso que exija captcha, sesión o una persona delante, entonces
    consta en REGISTRY, se añade como punto en #531 (comentario del agente en esa issue, sin
    editar su cuerpo) y no se intenta sortear."""
    seccion = _seccion()
    # No hubo ningún paso con captcha ni sesión: la entrada lo dice expresamente.
    assert "Captcha, sesión o persona delante" in seccion
    assert "ningún paso lo exigió" in seccion
    # Ningún fixture menciona un captcha: no hubo nada que sortear.
    for texto in FIXTURES.glob("*.txt"):
        assert "captcha" not in texto.read_text(encoding="utf-8").lower(), texto.name


def test_ca5_alcance_y_fixtures_sin_datos_personales() -> None:
    """CA5. Dado el alcance, entonces no se toca `src/`, ni `site/`, ni `curated/`: la historia
    solo cambia `REGISTRY.md`, fixtures y tests; y un test de aceptación
    (`tests/acceptance/test_historia_587.py`, sin red) comprueba que la entrada existe con su
    decisión y estado, que la tabla tiene las 28 celdas, que cada fixture tiene su
    procedencia y que ningún fichero nuevo contiene patrones de referencia catastral ni de
    DNI/NIF."""
    # 1. Ningún fichero de fixtures contiene patrones de referencia catastral ni de DNI/NIF.
    for ruta in sorted(FIXTURES.glob("*")):
        if ruta.is_file():
            texto = ruta.read_text(encoding="utf-8")
            assert not RE_CATASTRO.search(texto), f"referencia catastral en {ruta.name}"
            assert not RE_DNI_NIF.search(texto), f"patrón DNI/NIF en {ruta.name}"
            assert not RE_NOMBRE.search(texto), f"posible nombre de persona en {ruta.name}"
    # 2. Alcance: frente a origin/main, solo cambia REGISTRY.md en src/, site/ y curated/.
    try:
        salida = subprocess.run(
            ["git", "diff", "--name-only", "origin/main...HEAD", "--", "src", "site", "curated"],
            cwd=RAIZ,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        pytest.skip("sin git disponible para comparar con origin/main")
    if salida.returncode != 0:
        pytest.skip("sin referencia origin/main en este clon")
    cambios = [linea for linea in salida.stdout.splitlines() if linea.strip()]
    fuera = [c for c in cambios if c != RAIZ_REGISTRO]
    assert not fuera, f"la historia no debe tocar src/, site/ ni curated/: {fuera}"

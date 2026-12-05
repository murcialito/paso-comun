"""Tests de aceptación de la historia #590: verificar PARES (AHN Mesta, Chancillería,
Catastro de Ensenada) para los 7 municipios del piloto.

Sin red: comprueban el texto de REGISTRY.md y las fixtures grabadas.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]
REGISTRY = REPO / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
FIXTURES = REPO / "tests" / "fixtures" / "pares"
INICIO = "## PARES: AHN (Mesta), Real Chancillería de Valladolid y Catastro de Ensenada"
INE = ("28043", "28013", "28052", "28019", "28170", "28180", "28157")
REF_CATASTRAL = re.compile(r"\b\d{7}[A-Z]{2}\d{4}[A-Z]\d{4}[A-Z]{2}\b")
FONDOS = ("Mesta", "Chancillería", "Ensenada")


def _seccion() -> str:
    texto = REGISTRY.read_text(encoding="utf-8")
    inicio = texto.index(INICIO)
    fin = texto.find("\n## ", inicio + len(INICIO))
    return texto[inicio : fin if fin != -1 else len(texto)]


def _fila_campo(seccion: str, campo: str) -> str:
    return next(x for x in seccion.splitlines() if x.startswith(f"| {campo} |"))


def _celdas(fila: str) -> list[str]:
    return [c.strip() for c in fila.strip().strip("|").split("|")]


def _filas_territorio(seccion: str) -> list[list[str]]:
    filas = []
    for linea in seccion.splitlines():
        celdas = _celdas(linea) if linea.startswith("| ") else []
        if len(celdas) == 7 and celdas[0] in INE:
            filas.append(celdas)
    return filas


def test_ca1_entrada_de_pares_con_condiciones_literales_estado_y_decision() -> None:
    """Dado REGISTRY.md, cuando se abre tras esta historia, entonces tiene una entrada de PARES
    con: qué es, URL, condiciones de uso y reproducción literales (con la página donde se
    leyeron y fecha), estado (`confirmado`, `asumido` o `bloqueado`) y decisión propuesta
    (publicar / interno / solo cita; la de partida es solo cita)."""
    s = _seccion()
    assert "Portal de Archivos Españoles" in _fila_campo(s, "Qué es")
    assert "https://pares.cultura.gob.es/" in _fila_campo(s, "URL")
    condiciones = _fila_campo(s, "Condiciones de uso y reproducción (literal)")
    for cita in (
        "Está prohibido desnaturalizar el sentido de la información.",
        "marca de agua",
        "pueden reproducirse y utilizarse sin permiso previo",
        "Libre reproducción",
    ):
        assert cita in condiciones, cita
    pagina = _fila_campo(s, "Página y fecha de lectura")
    assert "aviso-legal" in pagina and re.search(r"\d{4}-\d{2}-\d{2}", pagina)
    estado = _fila_campo(s, "Estado")
    assert any(f"`{e}`" in estado for e in ("confirmado", "asumido", "bloqueado"))
    decision = _fila_campo(s, "Decisión propuesta")
    assert "**Solo cita**" in decision
    assert "archivo, signatura y URL" in decision


def test_ca1_las_citas_literales_estan_en_los_extractos_de_la_fuente() -> None:
    """Las frases entrecomilladas como literales en REGISTRY.md salen de los extractos de la
    fuente guardados en las fixtures (no están reescritas)."""
    aviso = (FIXTURES / "condiciones_aviso_legal_extracto.txt").read_text(encoding="utf-8")
    faq = (FIXTURES / "condiciones_preguntas_frecuentes_extracto.txt").read_text(
        encoding="utf-8"
    )
    condiciones = _fila_campo(_seccion(), "Condiciones de uso y reproducción (literal)")
    for frase in (
        "Está prohibido desnaturalizar el sentido de la información.",
        "Origen de los datos: Ministerio de Cultura.",
        "salvo que medie autorización expresa del Ministerio de Cultura.",
    ):
        assert frase in aviso, frase
        assert frase in condiciones, frase
    for frase in (
        "La marca de agua sirve para preservar los posibles derechos del Ministerio de Cultura",
        "pueden reproducirse y utilizarse sin permiso previo.",
        "MINISTERIO DE CULTURA, Archivo (indicar el nombre completo del Archivo)",
    ):
        assert frase in faq, frase
        assert frase in condiciones, frase


def test_ca2_tabla_por_municipio_con_fondos_signaturas_url_y_fecha() -> None:
    """Dado cada uno de los 7 municipios, cuando se consulta la búsqueda de PARES en los tres
    fondos, entonces hay una tabla por municipio con los fondos y signaturas relevantes, su URL
    de la ficha y la fecha de consulta; un municipio sin resultados consta «sin resultados en
    <fondo> (consulta del <fecha>, términos usados)»; un canal ilegible consta como tal."""
    s = _seccion()
    assert "https://pares.cultura.gob.es/ParesBusquedas20/catalogo/description/<id>" in s
    assert "2026-12-05" in s
    filas = _filas_territorio(s)
    for ine in INE:
        propias = [f for f in filas if f[0] == ine]
        fondos = {f[1] for f in propias}
        for fondo in FONDOS:
            presente = any(fondo in f for f in fondos)
            # Si no hay fila, debe constar «sin resultados en <fondo>» para ese municipio.
            if not presente:
                assert re.search(
                    rf"\*\*{ine} [^*]*{fondo}[^*]*\*\*: sin resultados", s
                ) or re.search(rf"\*\*{ine} [^*]*, {fondo}\*\*: sin resultados", s), (ine, fondo)
        for fila in propias:
            assert fila[2], fila
            assert fila[3], fila
            assert re.fullmatch(r"\d+|localidad \d+", fila[5]), fila
    # Cada ficha de la tabla se abrió: hay un id numérico en las filas de unidad documental.
    fichas = {f[5] for f in filas if f[5].isdigit()}
    assert len(fichas) >= 40
    assert "se abrió la ficha de cada unidad" in s
    assert "no es «no hay»" in s
    assert "términos usados" in s


def test_ca3_fixtures_reales_con_procedencia() -> None:
    """Dado el estado de la consulta, cuando se revisa tests/fixtures/pares/, entonces hay al
    menos una respuesta real mínima (HTML o JSON de una ficha o de un resultado de búsqueda)
    con su `.procedencia.json` (fuente, URL, fecha de descarga, condiciones). La respuesta no
    contiene nombres de personas ni sociedades ni imágenes."""
    for nombre in (
        "ficha_ahn_diversos_mesta_688_exp5.html",
        "busqueda_colmenar_vias_pecuarias.html",
        "ensenada_visor_colmenar_de_oreja.html",
        "condiciones_aviso_legal_extracto.txt",
        "condiciones_preguntas_frecuentes_extracto.txt",
    ):
        ruta = FIXTURES / nombre
        procedencia = json.loads(
            (FIXTURES / f"{nombre}.procedencia.json").read_text(encoding="utf-8")
        )
        assert procedencia["url"].startswith("https://pares.cultura.gob.es/"), nombre
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", procedencia["fecha_descarga"])
        assert procedencia["condiciones"] and procedencia["licencia"]
        assert procedencia["fuente"].startswith("PARES")
        datos = ruta.read_bytes()
        assert hashlib.sha256(datos).hexdigest() == procedencia["sha256"], nombre
        assert len(datos) == procedencia["bytes"], nombre
        texto = datos.decode("utf-8", errors="replace")
        assert "data:image" not in texto
        assert "@" not in texto.replace("@ArchivosEst", "").replace("@@@@", "").replace(
            "%@", ""
        ), nombre
        assert REF_CATASTRAL.search(texto) is None


def test_ca3_la_ficha_fixture_es_la_citada_en_el_registro() -> None:
    """La ficha grabada es una unidad real del fondo Diversos-Mesta (Colmenar de Oreja) y su
    signatura y URL son las de la tabla de REGISTRY.md."""
    texto = (FIXTURES / "ficha_ahn_diversos_mesta_688_exp5.html").read_text(encoding="utf-8")
    assert "DIVERSOS-MESTA,688,Exp.5" in texto
    assert "Libre reproducción" in texto
    assert "Condiciones de Acceso y Uso" in texto
    seccion = _seccion()
    assert "DIVERSOS-MESTA,688,Exp.5" in seccion and "6323643" in seccion
    busqueda = (FIXTURES / "busqueda_colmenar_vias_pecuarias.html").read_text(encoding="utf-8")
    assert "Todos los resultados (3)" in busqueda
    visor = (FIXTURES / "ensenada_visor_colmenar_de_oreja.html").read_text(encoding="utf-8")
    assert "AGS_CE_RG_L613_0744" in visor and "AGS_CE_RG_L613_0818" in visor


def test_ca4_captcha_y_persona_delante_marcados_sin_sortear() -> None:
    """Dado que PARES o una de sus páginas pida captcha o una persona delante, cuando ocurra,
    entonces se marca así en REGISTRY.md y se comenta en #531 para el fundador, sin sortearlo."""
    s = _seccion()
    bloque = s[s.index("### CA4") :]
    assert "no apareció ninguno" in bloque
    assert "#531" in bloque
    assert "no se intentó" in bloque
    assert "`no leídas`" in bloque


def test_ca5_sin_cambios_de_codigo_ni_referencias_catastrales() -> None:
    """Dado el diff completo, cuando se revisa, entonces no hay código en `src/parcel_intel/`
    ni capas en `site/`, y no aparece ninguna referencia catastral copiada de las fichas."""
    assert REF_CATASTRAL.search(_seccion()) is None
    for ruta in FIXTURES.iterdir():
        assert REF_CATASTRAL.search(ruta.read_text(encoding="utf-8", errors="replace")) is None
    try:
        cambiados = subprocess.run(
            ["git", "diff", "--name-only", "origin/main...HEAD"],
            cwd=REPO,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
    except (subprocess.CalledProcessError, FileNotFoundError):
        pytest.skip("sin origin/main para comparar el diff")
    for cambiado in cambiados:
        if cambiado.startswith("src/parcel_intel/"):
            assert cambiado == "src/parcel_intel/sources/REGISTRY.md", cambiado
        assert not cambiado.startswith("site/"), cambiado


def test_ca6_decalogo_sin_red() -> None:
    """Dado `tests/acceptance/test_historia_590.py`, cuando se ejecuta, entonces comprueba (sin
    red) que existe la entrada de PARES con condiciones literales, estado y decisión; que hay
    una tabla con los 7 municipios; y que la fixture y su procedencia existen y son válidas."""
    test_ca1_entrada_de_pares_con_condiciones_literales_estado_y_decision()
    test_ca2_tabla_por_municipio_con_fondos_signaturas_url_y_fecha()
    test_ca3_fixtures_reales_con_procedencia()
    municipios = {f[0] for f in _filas_territorio(_seccion())}
    assert municipios == set(INE)

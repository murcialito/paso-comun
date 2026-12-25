"""Historia #589: verificación de barreras y accesos de OpenStreetMap en el piloto (señal interna).

Son tests de documentación y de fixture: comprueban REGISTRY.md y tests/fixtures/osm_barreras/
según los criterios de la historia. No llaman a red.
"""

import json
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]
REGISTRY = REPO / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
FIXTURE_DIR = REPO / "tests" / "fixtures" / "osm_barreras"
FIXTURE = FIXTURE_DIR / "barreras_colmenar_gate.json"
PROCEDENCIA = FIXTURE_DIR / "barreras_colmenar_gate.procedencia.json"
INICIO = "## Sitios de interés"
TITULO_OSM = "### OpenStreetMap: barreras y accesos (historia #589)"

MUNICIPIOS = {
    "28043": "Colmenar de Oreja",
    "28013": "Aranjuez",
    "28052": "Chinchón",
    "28019": "Belmonte de Tajo",
    "28170": "Villaconejos",
    "28180": "Villarejo de Salvanés",
    "28157": "Valdelaguna",
}

LICENCIA_LITERAL = (
    "OpenStreetMap is open data, licensed under the Open Data Commons Open Database License (ODbL)"
)
URL_LICENCIA = "https://www.openstreetmap.org/copyright"
EXTENSIONES_TEXTO = {".py", ".html", ".js", ".mjs", ".json", ".css", ".md", ".txt"}
CLAVES_FIXTURE = {"type", "id", "lat", "lon", "tags"}
CLAVES_ETIQUETA = {"barrier", "access"}
# Forma de referencia catastral de 14 caracteres (patrón de Catastro).
REF_CATASTRAL = re.compile(r"\b\d{7}[A-Z]{2}\d{4}[A-Z]\d{4}[A-Z]{2}\b")
# Sufijos de sociedad y palabras de nombre de titular que no deben aparecer en el fixture.
SOCIEDAD = re.compile(
    r"\b(S\.?L\.?|S\.?A\.?|C\.?B\.?|S\.?C\.?|Sociedad|Hermanos|Herederos|Cooperativa)\b"
)


def _texto_registry() -> str:
    return REGISTRY.read_text(encoding="utf-8")


def _seccion_sitios() -> str:
    texto = _texto_registry()
    inicio = texto.index(INICIO)
    fin = texto.find("\n## ", inicio + len(INICIO))
    return texto[inicio : fin if fin != -1 else len(texto)]


def _subseccion_osm() -> str:
    seccion = _seccion_sitios()
    inicio = seccion.index(TITULO_OSM)
    fin = seccion.find("\n### ", inicio + len(TITULO_OSM))
    fin_seccion = seccion.find("\n---", inicio)
    limites = [p for p in (fin, fin_seccion) if p != -1]
    return seccion[inicio : min(limites) if limites else len(seccion)]


def _fila_osm_resumen() -> str:
    seccion = _seccion_sitios()
    return next(linea for linea in seccion.splitlines() if linea.startswith("| OpenStreetMap |"))


def _filas_municipio(subseccion: str) -> dict[str, str]:
    filas: dict[str, str] = {}
    for linea in subseccion.splitlines():
        for ine in MUNICIPIOS:
            if linea.startswith(f"| {ine} |"):
                filas[ine] = linea
    return filas


def test_ca1_fila_osm_canales_licencia_estado_y_decision() -> None:
    """Dado REGISTRY.md cuando se lee entonces la fila de OpenStreetMap lista los canales usados
    con su resultado (los fallidos con el motivo: `502`, tiempo agotado, vacío sospechoso), la
    fecha de la consulta, la licencia ODbL **literal** con su URL
    (`https://www.openstreetmap.org/copyright`), el estado (`verificado`, o `bloqueado` con el
    canal que no se pudo leer) y la decisión propuesta `Interno`."""
    fila = _fila_osm_resumen()
    assert "overpass-api.de" in fila
    assert "overpass.kumi.systems" in fila
    assert "2026-12-05" in fila
    assert "ODbL" in fila
    assert URL_LICENCIA in fila
    assert "`verificado`" in fila or "`bloqueado`" in fila
    assert "**Interno**" in fila
    # El canal fallido y su motivo quedan nombrados en la subsección, no solo en la fila.
    subseccion = _subseccion_osm()
    assert "502" in subseccion
    assert "No such file" in subseccion
    assert LICENCIA_LITERAL in subseccion
    assert URL_LICENCIA in subseccion
    assert "`Interno`" in subseccion
    assert "`bloqueado`" in subseccion


def test_ca2_tabla_siete_municipios_recuentos_y_pendiente_local() -> None:
    """Dado REGISTRY.md cuando se lee entonces hay una tabla con los 7 municipios (código y nombre)
    con el recuento por etiqueta (`barrier=gate`, `barrier=fence`, `access=private`, `access=no`)
    y, por municipio, cuántas están a ≤ 10 m y a ≤ 25 m de una vía pecuaria de #36 y de un camino
    del IGN. Si falta `data/derived` (por ejemplo en Actions), esas columnas dicen `pendiente-local`
    y el motivo; **no** se rellenan con 0 ni se estiman. Un municipio sin respuesta válida dice
    «sin recuento» y por qué, nunca 0."""
    subseccion = _subseccion_osm()
    cabecera = next(
        linea for linea in subseccion.splitlines() if linea.startswith("| INE | Municipio |")
    )
    for etiqueta in ("barrier=gate", "barrier=fence", "access=private", "access=no"):
        assert etiqueta in cabecera, etiqueta
    assert "vía pecuaria" in cabecera
    assert "camino IGN" in cabecera
    filas = _filas_municipio(subseccion)
    assert set(filas) == set(MUNICIPIOS)
    for ine, nombre in MUNICIPIOS.items():
        assert nombre in filas[ine], ine
        celdas = [c.strip() for c in filas[ine].strip("|").split("|")]
        distancias = celdas[-2:]
        for celda in distancias:
            # Ninguna distancia se rellena con 0 ni con una estimación: o está medida en local
            # («N / M», o «sin vías / M» si el término no tiene vías pecuarias) o dice
            # `pendiente-local`.
            medida = re.fullmatch(r"(\d+|sin vías) / \d+", celda)
            assert medida or "pendiente-local" in celda, (ine, celda)
        # Un recuento es una cifra o «sin recuento», nunca una celda vacía.
        for celda in celdas[2:7]:
            assert re.fullmatch(r"[\d.]+", celda) or celda == "sin recuento", (ine, celda)
    # La pasada local (2026-12-05) completó Chinchón y las distancias; el motivo del antiguo
    # `pendiente-local` y del «sin recuento» queda escrito.
    assert "sin recuento" in subseccion
    assert "data/derived" in subseccion
    assert "pendiente-local" in subseccion
    assert "Pasada local" in subseccion


def test_ca3_fixture_real_minimo_con_procedencia_y_sin_datos_personales() -> None:
    """Dado `tests/fixtures/osm_barreras/` cuando se abre entonces hay una respuesta real mínima
    (≤ 20 elementos, solo tipo, id, coordenadas y las claves `barrier`/`access`) con su
    `.procedencia.json` (URL de la consulta, texto de la consulta, fecha, canal, licencia ODbL y
    atribución). Ningún elemento lleva `name`, `operator`, `owner` ni otra etiqueta, y ningún texto
    del fixture parece un nombre de persona o sociedad ni una referencia catastral."""
    assert FIXTURE.is_file()
    assert PROCEDENCIA.is_file()
    datos = json.loads(FIXTURE.read_text(encoding="utf-8"))
    elementos = datos["elements"]
    assert 1 <= len(elementos) <= 20
    for elemento in elementos:
        assert set(elemento) == CLAVES_FIXTURE, elemento.get("id")
        assert elemento["type"] == "node"
        assert set(elemento["tags"]) <= CLAVES_ETIQUETA, elemento["id"]
        assert set(elemento["tags"]) - {"barrier"} <= {"access"}
        assert "barrier" in elemento["tags"]
    texto = FIXTURE.read_text(encoding="utf-8")
    for clave in ("name", "operator", "owner", "note", "description"):
        assert f'"{clave}"' not in texto, clave
    assert REF_CATASTRAL.search(texto) is None
    assert SOCIEDAD.search(texto) is None
    procedencia = json.loads(PROCEDENCIA.read_text(encoding="utf-8"))
    for clave in ("url_consulta", "consulta", "fecha_descarga", "canal", "licencia", "atribucion"):
        assert procedencia.get(clave), clave
    assert procedencia["licencia"].startswith("ODbL")
    assert procedencia["atribucion"] == "© OpenStreetMap contributors, ODbL 1.0"
    assert "[out:json]" in procedencia["consulta"]


def test_ca4_canal_con_captcha_o_token_se_marca_y_no_se_sortea() -> None:
    """Dado un canal que exija captcha, registro, token o una persona delante cuando se encuentra
    entonces se marca así en `REGISTRY.md`, se añade a la lista del fundador (#531) y no se intenta
    sortear. (Sin ningún canal así, la subsección lo dice expresamente.)"""
    subseccion = _subseccion_osm().lower()
    assert "captcha" in subseccion
    assert "no se encontró ninguno" in subseccion
    assert "sortear" in subseccion


OSM_PERMITIDOS = frozenset(
    {
        "src/parcel_intel/adapters/osm/__init__.py",
        "src/parcel_intel/adapters/osm/adapter.py",
        "src/parcel_intel/adapters/osm/client.py",
        "src/parcel_intel/adapters/osm/parsing.py",
        "src/parcel_intel/adapters/osm/query.py",
        "src/parcel_intel/domain/physical_barrier.py",
        "src/parcel_intel/ports/physical_barrier.py",
        "src/parcel_intel/cli/main.py",
        # Desde #644: la señal interna `barrera_osm` cita OSM en su documentación.
        "src/parcel_intel/domain/barrier_signal.py",
        "src/parcel_intel/ports/barrier_signal_sink.py",
        # Desde #1028 (ADR 0171): la descarga local de viales de OSM.
        "src/parcel_intel/adapters/osm/roads.py",
        "src/parcel_intel/application/download_osm_roads.py",
        "src/parcel_intel/domain/osm_road.py",
        "src/parcel_intel/ports/osm_road.py",
    }
)


def test_ca5_sin_codigo_ni_web_de_osm_fuera_de_registry() -> None:
    """Dado el diff de la PR cuando se revisa entonces no toca `src/parcel_intel/` (salvo
    `sources/REGISTRY.md`), `site/`, `data/` ni `curated/`, y `REGISTRY.md` mantiene OSM como
    `Interno` sin ninguna capa ni enlace de OSM en el mapa."""
    for carpeta in ("src/parcel_intel", "site"):
        for ruta in (REPO / carpeta).rglob("*"):
            if not ruta.is_file() or ruta.suffix not in EXTENSIONES_TEXTO:
                continue
            if ruta == REGISTRY or "__pycache__" in ruta.parts:
                continue
            # Desde #643 (ADR 0121) la descarga local de OSM vive en estos ficheros; en `site/`
            # y en el resto del código sigue sin haber nada de OSM.
            if (
                carpeta == "src/parcel_intel"
                and ruta.relative_to(REPO).as_posix() in OSM_PERMITIDOS
            ):
                continue
            texto = ruta.read_text(encoding="utf-8", errors="ignore").lower()
            assert "overpass" not in texto, ruta.relative_to(REPO)
            assert "openstreetmap" not in texto, ruta.relative_to(REPO)
    assert "**Interno**" in _fila_osm_resumen()


def test_ca6_comprobacion_sin_red() -> None:
    """Dado `tests/acceptance/test_historia_589.py` cuando corre sin red entonces comprueba CA1 a
    CA5 sobre el texto de `REGISTRY.md` y el fixture (los 7 municipios en la tabla, un estado
    válido, la licencia literal, `Interno`, el fixture sin claves fuera de la lista blanca y con
    procedencia, ninguna referencia catastral)."""
    test_ca1_fila_osm_canales_licencia_estado_y_decision()
    test_ca2_tabla_siete_municipios_recuentos_y_pendiente_local()
    test_ca3_fixture_real_minimo_con_procedencia_y_sin_datos_personales()
    test_ca4_canal_con_captcha_o_token_se_marca_y_no_se_sortea()
    test_ca5_sin_codigo_ni_web_de_osm_fuera_de_registry()
    assert REF_CATASTRAL.search(_seccion_sitios()) is None

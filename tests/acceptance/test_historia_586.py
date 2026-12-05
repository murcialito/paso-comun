"""Tests de aceptación de la historia #586: verificar el NGBE (IGN) en los 7 municipios.

Sin red: comprueban el texto de REGISTRY.md y la fixture grabada.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]
REGISTRY = REPO / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
FIXTURES = REPO / "tests" / "fixtures" / "nomenclator_ign"
INICIO = "## NGBE en los 7 municipios del piloto (historia #586)"
INE = ("28043", "28013", "28052", "28019", "28170", "28180", "28157")
REF_CATASTRAL = re.compile(r"\b\d{7}[A-Z]{2}\d{4}[A-Z]\d{4}[A-Z]{2}\b")
API = "https://api-features.ign.es/collections/namedplace/items"


def _seccion() -> str:
    texto = REGISTRY.read_text(encoding="utf-8")
    inicio = texto.index(INICIO)
    fin = texto.find("\n## ", inicio + len(INICIO))
    return texto[inicio : fin if fin != -1 else len(texto)]


def _fila_campo(seccion: str, campo: str) -> str:
    return next(x for x in seccion.splitlines() if x.startswith(f"| {campo} |"))


def _celdas(fila: str) -> list[str]:
    return [c.strip() for c in fila.strip().strip("|").split("|")]


def test_ca1_fila_del_ngbe_con_servicio_licencia_atribucion_y_decision() -> None:
    """Dado `REGISTRY.md`, cuando se lee la fila del NGBE, entonces lleva: URL del servicio y
    de la descarga, formato, licencia literal con su estado, la atribución literal, la fecha
    de lectura y la decisión propuesta."""
    s = _seccion()
    servicio = _fila_campo(s, "Servicio de entidades (API Features)")
    assert API in servicio
    assert "GeoJSON" in servicio
    assert "WFS" in _fila_campo(s, "Otros servicios de descarga")
    descarga = _fila_campo(s, "Descarga")
    assert "https://centrodedescargas.cnig.es/" in descarga
    assert ".accdb" in descarga and "GML" in descarga
    licencia = _fila_campo(s, "Licencia literal")
    assert "NGBE CC-BY 4.0 ign.es" in licencia
    assert "Orden FOM/2807/2015" in licencia
    assert "`confirmado`" in _fila_campo(s, "Estado de la licencia")
    assert "NGBE Continua CC-BY 4.0 ign.es" in _fila_campo(s, "Atribución literal")
    assert re.search(r"\d{4}-\d{2}-\d{2}", _fila_campo(s, "Fecha de lectura"))
    decision = _fila_campo(s, "Decisión propuesta")
    assert any(p in decision for p in ("**Publicar**", "**Interno**", "**Solo cita**"))
    # La fila de #214 sigue siendo una sola (se amplía, no se duplica).
    texto = REGISTRY.read_text(encoding="utf-8")
    assert texto.count("| Nomenclátor Geográfico Básico (NGBE), IGN/CNIG |") == 1


def test_ca2_tabla_por_municipio_con_tipos_fuente_y_distancias() -> None:
    """Dado el NGBE, cuando se consultan los 7 municipios, entonces `REGISTRY.md` recoge una
    tabla por municipio con el recuento por tipo de entidad relevante (fuente, abrevadero,
    descansadero, puente y otros), el recuento por valor del campo `fuente`, y por entidad su
    posición y su distancia a la vía pecuaria más cercana; un tipo ausente consta con 0."""
    s = _seccion()
    lineas = s.splitlines()
    cabecera = next(x for x in lineas if x.startswith("| Concepto |"))
    for ine in INE:
        assert ine in cabecera
    conceptos = (
        "«Fuente»",
        "«Abrevadero»",
        "«Descansadero»",
        "«Puente»",
        "Hidrónimo puntual",
        "Construcción/instalación abierta",
    )
    for concepto in conceptos:
        fila = next(x for x in lineas if x.startswith("| ") and concepto in x.split("|")[1])
        celdas = _celdas(fila)
        assert len(celdas) == 1 + len(INE) + 1, concepto
        assert all(c.isdigit() for c in celdas[1:]), concepto
    for ausente in ("«Abrevadero»", "«Descansadero»", "«Puente»", "«Fuente»"):
        fila = next(x for x in lineas if x.startswith("| Clase " + ausente))
        assert _celdas(fila)[1:] == ["0"] * (len(INE) + 1)
    assert "| `fuente` |" in s
    assert "`MITMA.IGN.BTN25`" in s
    por_entidad = [x for x in lineas if re.match(r"\| \d{5} \| \d+ \| [A-Z]", x)]
    assert len(por_entidad) == 32
    for linea in por_entidad:
        celdas = _celdas(linea)
        assert celdas[0] in INE
        e, n, dist = int(celdas[5]), int(celdas[6]), int(celdas[7])
        assert 300_000 < e < 700_000 and 4_000_000 < n < 5_000_000 and dist >= 0
    # Un municipio no consultado constaría como tal, nunca como 0: aquí se consultaron los 7.
    assert "no hay municipios «no consultados»" in s


def test_ca3_fixture_con_procedencia_y_campos_de_la_tabla() -> None:
    """Dado el servicio, cuando se graba una respuesta mínima real, entonces queda en
    `tests/fixtures/nomenclator_ign/` con su `.procedencia.json` (URL, fecha de descarga y
    licencia) y el test comprueba que los campos que usa la tabla (clase de entidad,
    `fuente`, geometría) están en ella."""
    ruta = FIXTURES / "namedplace_muestra.procedencia.json"
    procedencia = json.loads(ruta.read_text(encoding="utf-8"))
    assert procedencia["url"].startswith("https://api-features.ign.es/")
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", procedencia["fecha_descarga"])
    assert procedencia["licencia"] == "CC BY 4.0"
    ruta = FIXTURES / "namedplace_muestra.geojson"
    entidades = json.loads(ruta.read_text(encoding="utf-8"))["features"]
    assert len(entidades) >= 3
    tipos = {f["properties"]["tipo"] for f in entidades}
    esperados = {"Hidrónimo puntual", "Construcción/instalación abierta", "Camino y vía pecuaria"}
    assert tipos >= esperados
    for f in entidades:
        props = f["properties"]
        assert props["tipo"] and props["codigo_ngbe"] and props["fuente"]
        assert f["geometry"]["type"] == "Point"
        lon, lat = f["geometry"]["coordinates"][:2]
        assert -4 < lon < -3 and 39.5 < lat < 40.5


def test_ca4_canales_ilegibles_marcados_como_no_leidos() -> None:
    """Dado que algún canal exija captcha o una persona delante, cuando se encuentre,
    entonces se marca así en `REGISTRY.md` y pasa a la lista del fundador (#531), sin
    intentar sortearlo; un canal ilegible consta como «no leído», no como «no hay»."""
    s = _seccion()
    bloque = s[s.index("**Canales sin leer o con reserva (CA4).**") :]
    assert "`no leído`" in bloque
    assert "captcha" in bloque
    assert "#531" in bloque
    assert "No se ha intentado sortearlo" in bloque
    assert "`no leída`" in bloque


def test_ca5_sin_cambios_de_codigo_ni_titularidad_ni_personas() -> None:
    """Dado el diff de la PR, cuando se revisa, entonces no hay cambios en
    `src/parcel_intel/` (salvo `sources/REGISTRY.md`), ni en `site/`, ni datos de
    titularidad; ningún nombre de persona o sociedad ni referencia catastral en fixtures
    ni tabla."""
    s = _seccion()
    assert REF_CATASTRAL.search(s) is None
    for palabra in ("propietario", "titular"):
        assert palabra not in s.lower(), palabra
    for ruta in FIXTURES.iterdir():
        assert REF_CATASTRAL.search(ruta.read_text(encoding="utf-8")) is None
    # Las etiquetas (que pueden ser nombres de persona) no están en la tabla por entidad.
    assert "sin etiquetas" in s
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
    """Dado el decálogo de CA1–CA5, cuando se ejecuta
    `uv run pytest tests/acceptance/test_historia_586.py -m acceptance`, entonces el test
    (sin red) comprueba que la fila del NGBE tiene los campos de CA1, que la tabla de CA2
    recoge los 7 municipios con los tipos pedidos, y que la fixture de CA3 y su procedencia
    existen."""
    test_ca1_fila_del_ngbe_con_servicio_licencia_atribucion_y_decision()
    test_ca2_tabla_por_municipio_con_tipos_fuente_y_distancias()
    test_ca3_fixture_con_procedencia_y_campos_de_la_tabla()
    test_ca4_canales_ilegibles_marcados_como_no_leidos()
    assert (FIXTURES / "namedplace_muestra.geojson").is_file()
    assert (FIXTURES / "namedplace_muestra.procedencia.json").is_file()

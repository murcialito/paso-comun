"""Historia #588: verificar los vuelos intermedios de la Fototeca del CNIG (1945-1986)."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
FIXTURES = ROOT / "tests" / "fixtures" / "fototeca_cnig"
TITLE = "## Fototeca Digital del CNIG: vuelos serie A, Interministerial y Nacional (historia #588)"
INES = {"28043", "28013", "28052", "28019", "28170", "28180", "28157"}


def _entry() -> str:
    text = REGISTRY.read_text(encoding="utf-8")
    assert TITLE in text
    start = text.index(TITLE) + len(TITLE)
    rest = text[start:]
    match = re.search(r"^## ", rest, re.M)
    return rest[: match.start()] if match else rest


def test_ca1_entrada_con_los_campos() -> None:
    """CA1. Dado REGISTRY.md, cuando se lee, entonces contiene una entrada de la Fototeca del
    CNIG con qué es, URL, cobertura por vuelo, formato, descarga, licencia literal, estado,
    fechas y decisión propuesta."""
    e = _entry()
    assert "https://fototeca.cnig.es/" in e
    assert "http://ftpcdd.cnig.es/" in e
    for vuelo in ("Serie A", "Interministerial", "Nacional"):
        assert vuelo in e
    for campo in ("sin ortorrectificar", "Fotograma, no mosaico", "Resolución de escaneo"):
        assert campo in e
    m = re.search(r"<AccessConstraints>([^<]+)</AccessConstraints>", e)
    assert m is not None and m.group(1).strip() == "CC BY 4.0 scne.es"
    estado = re.search(r"Estado de la fuente: \*\*`(\w+)`\*\*", e)
    assert estado is not None and estado.group(1) in {"confirmado", "asumido", "bloqueado"}
    assert re.search(r"Fecha de descarga: \d{4}-\d{2}-\d{2}", e)
    assert "Fecha de publicación" in e
    decision = e[e.index("### Decisión propuesta") :]
    assert "solo uso interno" in decision and "solo cita" in decision


def test_ca2_tabla_municipio_por_vuelo() -> None:
    """CA2. Dada la entrada, cuando se lee, entonces incluye una tabla municipio × vuelo con los
    7 municipios y, en cada celda, hay / no hay cobertura, escala y fecha de vuelo."""
    e = _entry()
    seccion = e[e.index("### Cobertura por municipio") :]
    seccion = seccion[: seccion.index("### Licencia")]
    filas = [ln for ln in seccion.splitlines() if re.match(r"\| .+ \| \d{5} \|", ln)]
    assert {re.search(r"\| (\d{5}) \|", ln).group(1) for ln in filas} == INES  # type: ignore[union-attr]
    assert len(filas) == 7
    for ln in filas:
        celdas = [c.strip() for c in ln.strip().strip("|").split("|")][2:]
        assert len(celdas) == 3
        for c in celdas:
            assert c, "celda vacía"
            assert c.startswith(("hay", "no hay", "no comprobado"))
            if c.startswith("hay"):
                assert re.search(r"\d{2}/\d{4}|\d{2}/\d{2}/\d{4}", c)
    cabecera = [ln for ln in seccion.splitlines() if ln.startswith("| Municipio")][0]
    for escala in ("1:43.000", "1:18.000", "1:30.000"):
        assert escala in cabecera


def test_ca3_fixtures_con_procedencia() -> None:
    """CA3. Dada la verificación, cuando termina, entonces hay una respuesta real mínima grabada
    en tests/fixtures/fototeca_cnig/ con su procedencia (URL, fecha, licencia, sha256)."""
    prov = json.loads((FIXTURES / "procedencia.json").read_text(encoding="utf-8"))
    assert prov["licencia"] and prov["fecha_descarga"] and prov["fuente"]
    assert prov["archivos"]
    for a in prov["archivos"]:
        f = FIXTURES / a["fichero"]
        assert f.is_file(), a["fichero"]
        assert a["url"].startswith("https://")
        assert hashlib.sha256(f.read_bytes()).hexdigest() == a["sha256"]
    nombres = {a["fichero"] for a in prov["archivos"]}
    for ine in INES:
        for capa in ("americano_serie_a", "interministerial_1973_86", "nacional_1980_86"):
            assert f"gfi_{ine}_{capa}.gml" in nombres
    # sin titularidad ni referencias catastrales
    for f in FIXTURES.iterdir():
        t = f.read_text(encoding="utf-8").lower()
        assert not re.search(r"\b\d{7}[a-z]{2}\d{4}[a-z]\d{4}[a-z]{2}\b", t)
        assert "titular" not in t.replace("titularidad", "") or f.name == "help.json"


def test_ca4_nada_bloqueado_por_captcha_o_login() -> None:
    """CA4. Dado que algún paso exija captcha, login o una persona delante, cuando ocurra,
    entonces se marca como `bloqueado`... (aquí: la entrada declara explícitamente lo que no se
    pudo leer y no intenta sortear nada)."""
    e = _entry()
    assert "No leídos / sin comprobar" in e
    assert "#531" in e


def test_ca5_alcance_sin_codigo_ni_sitio() -> None:
    """CA5. Dado el alcance, cuando se revisa la PR, entonces no toca src/parcel_intel/ (salvo
    REGISTRY.md) ni site/."""
    out = subprocess.run(
        ["git", "diff", "--name-only", "origin/main...HEAD"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.split()
    for path in out:
        assert not path.startswith("site/"), path
        if path.startswith("src/parcel_intel/"):
            assert path == "src/parcel_intel/sources/REGISTRY.md", path


def test_ca6_el_test_corre_sin_red() -> None:
    """CA6. Dado el test, cuando se ejecuta sin red, entonces comprueba la entrada, la tabla y
    las fixtures (este módulo solo lee ficheros locales)."""
    fuente = Path(__file__).read_text(encoding="utf-8")
    imports = re.findall(r"^(?:import|from) (\w+)", fuente, re.M)
    assert not {"urllib", "requests", "httpx", "socket"} & set(imports)

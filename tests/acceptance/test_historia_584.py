"""Historia #584: verificar el Callejero de la Comunidad de Madrid (Nomecalles).

Historia solo de documentación: el resultado vive en `src/parcel_intel/sources/REGISTRY.md`
(sección «Callejero de la Comunidad de Madrid (Nomecalles)») y en
`tests/fixtures/callejero_madrid/`.
Sin red.
"""

import csv
import json
import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
REGISTRY = (RAIZ / "src/parcel_intel/sources/REGISTRY.md").read_text(encoding="utf-8")
TITULO = (
    "## Callejero de la Comunidad de Madrid (Nomecalles): viales, licencia y cobertura "
    "(historia #584)"
)
SECCION = REGISTRY.split(TITULO, 1)[1].split("\n## ", 1)[0]
FIXTURES = RAIZ / "tests" / "fixtures" / "callejero_madrid"
AMBITO = {
    "28043": "Colmenar de Oreja",
    "28013": "Aranjuez",
    "28052": "Chinchón",
    "28019": "Belmonte de Tajo",
    "28170": "Villaconejos",
    "28180": "Villarejo de Salvanés",
    "28157": "Valdelaguna",
}


def _filas_tabla() -> list[list[str]]:
    filas = []
    for linea in SECCION.splitlines():
        celdas = [c.strip() for c in linea.strip().strip("|").split("|")]
        if linea.startswith("|") and len(celdas) >= 7 and re.fullmatch(r"28\d{3}", celdas[1]):
            filas.append(celdas)
    return filas


def test_ca1_entrada_con_campos() -> None:
    """CA1. Dado `REGISTRY.md`, cuando se lee, entonces contiene una entrada del Callejero de
    la Comunidad de Madrid con: qué es, URL de la ficha y de la descarga ATOM, licencia literal,
    estado, códigos y fechas, y la decisión propuesta con su porqué."""
    assert "**Qué es**" in SECCION
    assert "https://datos.gob.es/catalogo/a13002908-callejero-de-la-comunidad-de-madrid1" in SECCION
    atom = "https://idem.comunidad.madrid/recursos_cat_geo/Catalogo/atom/ds.cm_callejero.xml"
    assert atom in SECCION
    assert "«CC BY 4.0 Comunidad de Madrid»" in SECCION
    estado = re.search(r"\*\*Estado: `(\w+)`", SECCION)
    assert estado is not None and estado.group(1) in {"confirmado", "asumido", "bloqueado"}
    for codigo in ("CDVIAL", "CDTVIA", "CDMUNICIPI"):
        assert codigo in SECCION
    for fecha in ("2026-01-28", "2026-12-05"):
        assert fecha in SECCION
    decision = SECCION.split("### Decisión propuesta", 1)[1]
    assert "interno" in decision and "cita" in decision and "Licencia" in decision


def test_ca2_tabla_siete_municipios() -> None:
    """CA2. Dada la entrada, cuando se lee, entonces incluye una tabla con los 7 municipios y,
    por cada uno: nº de vías con nombre, caminos/veredas/cañadas (por tipo y por nombre) y si
    trae geometría de eje; nunca una celda vacía."""
    filas = _filas_tabla()
    assert {f[1] for f in filas} == set(AMBITO)
    assert len(filas) == 7
    for fila in filas:
        assert fila[0] == AMBITO[fila[1]]
        assert all(c for c in fila)
        assert fila[2].isdigit()
        assert "Eje" in fila[5]


def test_ca2_tabla_cuadra_con_la_fixture() -> None:
    """CA2 (comprobación cruzada). Los recuentos por tipo de la tabla salen de la fixture."""
    tipos = {"Cmno", "Vreda", "C¤ada", "Senda", "Crril", "Pista"}
    por_tipo: dict[str, int] = {}
    with (FIXTURES / "calles_ambito_caminos.csv").open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if r["CDTVIA"] in tipos:
                clave = "28" + r["CDMUNICIPI"]
                por_tipo[clave] = por_tipo.get(clave, 0) + 1
    for fila in _filas_tabla():
        assert fila[3].startswith(str(por_tipo[fila[1]]) + " ")


def test_ca3_fixtures_con_procedencia() -> None:
    """CA3. Dada la verificación, cuando termina, entonces hay una respuesta real mínima grabada
    en `tests/fixtures/callejero_madrid/` con su procedencia (URL, fecha de descarga, licencia,
    sha256); sin titularidad ni referencias catastrales."""
    import hashlib

    proc = json.loads((FIXTURES / "procedencia.json").read_text(encoding="utf-8"))
    assert proc["licencia"] == "CC BY 4.0 Comunidad de Madrid"
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", proc["fecha_descarga"])
    assert proc["ficheros"]
    for nombre, meta in proc["ficheros"].items():
        assert meta["url"].startswith("https://idem.comunidad.madrid/")
        contenido = (FIXTURES / nombre).read_bytes()
        assert hashlib.sha256(contenido).hexdigest() == meta["sha256"], nombre
    # Solo ficheros: desde #624 el directorio es un paquete de Python (`__pycache__`).
    texto = "\n".join(p.read_text(encoding="utf-8") for p in FIXTURES.iterdir() if p.is_file())
    assert not re.search(r"\b\d{7}[A-Z]{2}\d{4}[A-Z]\b", texto)
    assert "titular" not in texto.lower() or "sin titularidad" in texto.lower()
    assert "data/raw/callejero_madrid" in SECCION


def test_ca4_sin_bloqueo() -> None:
    """CA4. Dado que algún paso exija captcha, login o una persona delante, cuando ocurra,
    entonces se marca como `bloqueado`: aquí ningún paso lo exigió y la entrada lo dice."""
    assert "Nada exigió captcha, login ni una persona delante" in SECCION


def test_ca5_alcance_sin_codigo_ni_sitio() -> None:
    """CA5. Dado el alcance, cuando se revisa la PR, entonces no toca `src/parcel_intel/` (salvo
    `REGISTRY.md`) ni `site/`."""
    base = subprocess.run(
        ["git", "merge-base", "HEAD", "origin/main"], cwd=RAIZ, capture_output=True, text=True
    )
    if base.returncode != 0:
        pytest.skip("sin origin/main")
    diff = subprocess.run(
        ["git", "diff", "--name-only", base.stdout.strip(), "HEAD"],
        cwd=RAIZ,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    for ruta in diff:
        assert not ruta.startswith("site/"), ruta
        if ruta.startswith("src/parcel_intel/"):
            assert ruta == "src/parcel_intel/sources/REGISTRY.md", ruta


def test_ca6_el_propio_test_existe_sin_red() -> None:
    """CA6. Dado el test de aceptación, cuando se ejecuta sin red, entonces comprueba la
    entrada, los 7 municipios y las fixtures con procedencia (los tests de arriba)."""
    for nombre in ("procedencia.json", "calles_ambito_caminos.csv", "callejero_cm_feed.xml"):
        assert (FIXTURES / nombre).is_file()

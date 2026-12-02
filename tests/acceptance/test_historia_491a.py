"""Historia #493 (hija de #491): ediciones intermedias del MTN50 y del MTN25 en el ámbito.

Los tests no llaman a red: leen las fixtures grabadas por ``scripts/verificar_mtn_ediciones.py``
en ``tests/fixtures/caminos/mtn_ediciones/`` y el registro. Los criterios de integración se
verificaron contra la red el 2026-12-02 (ver REGISTRY.md); aquí se comprueba que lo grabado y
lo anotado casan. Los docstrings copian el criterio literal.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]
FIX = REPO / "tests" / "fixtures" / "caminos" / "mtn_ediciones"
REGISTRY = (REPO / "src" / "parcel_intel" / "sources" / "REGISTRY.md").read_text(encoding="utf-8")
SECCION = REGISTRY[REGISTRY.index("## Ediciones intermedias del MTN50 (1934-1975)") :]
AMBITO = {"28043", "28013", "28052", "28019", "28170", "28180", "28157"}


def _json(nombre: str) -> dict[str, Any]:
    datos: dict[str, Any] = json.loads((FIX / nombre).read_text(encoding="utf-8"))
    return datos


def _seccion(titulo: str) -> str:
    inicio = SECCION.index(f"### {titulo}")
    siguiente = SECCION.find("\n### ", inicio + 1)
    return SECCION[inicio : siguiente if siguiente != -1 else None]


def _hojas() -> dict[str, set[str]]:
    hj = _json("hojas.json")
    salida: dict[str, set[str]] = {"MTN50": set(), "MTN25": set()}
    for datos in hj["municipios"].values():
        for producto in salida:
            salida[producto].update(h["numero"] for h in datos[producto])
    return salida


def test_ca1_registro_lista_por_hoja_las_ediciones_con_fecha_y_canales() -> None:
    """CA1. Dadas las hojas MTN50 y MTN25 que cubren cada uno de los 7 municipios, cuando se
    consultan los servicios del IGN (WMS, `GetCapabilities`, ficha del Centro de Descargas),
    entonces `REGISTRY.md` lista por hoja las ediciones disponibles (año, escala, producto)
    con la fecha de consulta y los canales consultados, incluidos los que no se pudieron leer.
    """
    hj = _json("hojas.json")
    assert set(hj["municipios"]) == AMBITO
    for datos in hj["municipios"].values():
        assert datos["MTN50"] and datos["MTN25"]  # todo municipio tiene hoja de los dos productos
        assert datos["puntos_sin_hoja"] == {"MTN50": 0, "MTN25": 0}
    hojas = _hojas()
    assert hojas["MTN50"] == {"0582", "0583", "0605", "0606", "0630"}
    assert len(hojas["MTN25"]) == 12

    # El año de cada edición MTN50 sale de la ficha de detalle y se lista en el registro.
    fichas = _json("fichas.json")
    ca1 = _seccion("CA1")
    for clave, ficha in fichas.items():
        if not isinstance(ficha, dict):
            continue
        producto, hoja = clave.split(":")
        assert hoja in ca1
        for archivo in ficha["archivos"]:
            assert archivo["escala"] == ("50000" if producto == "MTN50" else "25000")
            if producto == "MTN50" and 1934 <= int(archivo["anio"]) <= 1975:
                assert archivo["anio"] in ca1, (hoja, archivo["anio"])
    assert "2026-12-02" in SECCION
    # Canales consultados y canales ilegibles.
    for canal in (
        "GetFeatureInfo",
        "GetCapabilities",
        "Centro de Descargas",
        "No se pudieron leer",
    ):
        assert canal in ca1
    servicios = _json("servicios.json")
    for servicio in servicios.values():
        if isinstance(servicio, dict) and servicio.get("status") == 404:
            assert servicio["url"] in ca1  # lo que no se pudo leer consta con su URL
    # La edición de 1995 solo existe en la hoja 0606-1.
    anios_0606_1 = {a["anio"] for a in fichas["MTN25:0606-1"]["archivos"]}
    assert "1995" in anios_0606_1
    for clave, ficha in fichas.items():
        if clave.startswith("MTN25:") and clave != "MTN25:0606-1":
            assert "1995" not in {a["anio"] for a in ficha["archivos"]}, clave


def test_ca2_acceso_a_cada_edicion_sin_captcha_o_bloqueado() -> None:
    """CA2. Dada cada edición intermedia encontrada, cuando se pide una ventana con `GetMap`
    (o se abre su ficha de descarga), entonces `REGISTRY.md` dice si el acceso funciona sin
    captcha, con tamaño, sha256 y resolución efectiva de una ventana de ejemplo, o la marca
    `bloqueado` con el motivo.
    """
    fichas = _json("fichas.json")
    for clave, ficha in fichas.items():
        if isinstance(ficha, dict):
            assert ficha["status"] == 200, clave
            assert ficha["recaptcha_v3"] and ficha["pre_autorizacion"], clave
    ca2 = _seccion("CA2")
    assert "`bloqueado`" in ca2 and "reCAPTCHA v3" in ca2

    # El WMS ignora TIME/EDITION/YEAR y solo sirve la primera edición.
    imagenes = _json("imagenes.json")
    sondeo = imagenes["_sondeo_ediciones"]
    for extra in ("TIME=1934", "TIME=1948", "TIME=1968", "TIME=1975", "EDITION=1948"):
        assert sondeo[extra]["igual_que_la_referencia"] is True, extra
    assert "siete respuestas idénticas" in SECCION

    # Ventana de ejemplo: tamaño, sha256 y resolución efectiva; la fixture casa con el registro.
    for clave, hoja in (("MTN50:0606", "MTN50"), ("MTN25:0606-1", "MTN25")):
        fila = imagenes[clave]
        assert fila["status"] == 200 and fila["content_type"] == "image/png"
        assert fila["sha256"][:12] in ca2
        assert f"{fila['bytes']:,}".replace(",", ".") in ca2
        png = (FIX / f"recorte_{hoja}_{clave.split(':')[1]}.png").read_bytes()
        assert hashlib.sha256(png).hexdigest() == fila["sha256"]
        assert len(png) == fila["bytes"]
    for clave, fila in imagenes.items():
        if clave.startswith("_"):
            continue
        assert fila["status"] == 200 and fila["content_type"] == "image/png", clave
        assert "curva_gradiente_normalizada_0_25mpx" in fila, clave
    assert "≈ 4 m/px" in ca2 and "≈ 2 m/px" in ca2


def test_ca3_licencia_y_atribucion_por_edicion() -> None:
    """CA3. Dada la licencia y los metadatos de cada edición, cuando se leen, entonces
    `REGISTRY.md` fija por edición si es CC BY 4.0, la atribución literal de obra derivada y
    si algo (p. ej. la minuta de 1963) queda fuera de lo publicable.
    """
    detalles = _json("detalles.json")
    archivos = {k: v for k, v in detalles.items() if k != "fecha_consulta"}
    assert len(archivos) == 75
    esperada = {
        "MTN50ImpresoSerie": "Obra derivada de MTN50ImpresoSerie 1875-2026 CC-BY 4.0 ign.es",
        "MTN25ImpresoSerie": "Obra derivada de MTN25ImpresoSerie 1975-2026 CC-BY 4.0 ign.es",
    }
    ca3 = _seccion("CA3")
    for sec, fila in archivos.items():
        assert fila["licencia_compatible_cc_by_4_0"] is True, sec
        assert fila["orden_fom_2807_2015"] is True, sec
        assert fila["atribucion_obra_derivada"] == [esperada[fila["serie_licencia"]]], sec
    for literal in esperada.values():
        assert literal in ca3
    assert "Nada de lo leído queda fuera de lo publicable" in ca3
    assert "minuta de 1963" in ca3
    # La fixture de detalle conserva la fórmula literal del IGN.
    html = (FIX / "det_10285.html").read_text(encoding="utf-8", errors="replace")
    assert "Obra derivada de MTN50ImpresoSerie 1875-2026 CC-BY 4.0" in html
    plano = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
    assert re.search(r"compatible con CC-BY 4\.0", plano)


def test_ca4_leyenda_y_clases_de_camino() -> None:
    """CA4. Dada la leyenda de cada edición, cuando se lee en una ventana de ejemplo, entonces
    `REGISTRY.md` anota qué clases de camino distingue (vecinal, herradura, senda…) y si el
    WMS permite verlas a la resolución disponible.
    """
    ca4 = _seccion("CA4")
    assert "el WMS no sirve leyenda" in ca4
    # La leyenda del WMS es un PNG de 75 bytes sin contenido: lo grabado lo prueba.
    leyenda = (FIX / "getlegendgraphic_MTN50.png").read_bytes()
    assert leyenda[:4] == b"\x89PNG" and len(leyenda) == 75
    assert "LegendURL" not in (FIX / "cap_primera-edicion-mtn.xml").read_text(encoding="utf-8")
    for clase in ("senda", "camino", "carretera", "vía pecuaria"):
        assert clase in ca4.lower()
    # Las reediciones no se han visto: se dice, no se inventa.
    assert "No observado" in ca4
    assert "A ≈ 4 m/px" in ca4 or "≈ 4 m/px" in ca4


def test_ca5_recomendacion_por_edicion_y_fixtures_con_procedencia() -> None:
    """CA5. Dado lo anterior, cuando se termina, entonces `REGISTRY.md` cierra con una
    recomendación por edición (georreferenciar / descartar y por qué) y las fixtures
    (respuestas de capacidades y recortes pequeños) quedan en `tests/fixtures/caminos/` con su
    procedencia; ninguna prueba llama a red.
    """
    ca5 = _seccion("CA5")
    filas = [linea for linea in ca5.splitlines() if linea.startswith("| ") and "---" not in linea]
    assert len(filas) >= 6  # cabecera y una fila por grupo de ediciones
    for fila in filas[1:]:
        celdas = [c.strip() for c in fila.strip("|").split("|")]
        assert len(celdas) == 3 and celdas[2], fila  # edición, recomendación, motivo
        assert re.search(r"[Dd]escartar|[Gg]eorreferenciar", celdas[1]), fila
    assert "baje a mano el zip de la 0606 de 1948" in ca5

    procedencia = _json("procedencia.json")
    for clave in ("fuente", "licencia", "fecha_descarga", "generado_por"):
        assert procedencia[clave], clave
    assert "CC BY 4.0" in procedencia["licencia"]
    assert (FIX / "cap_primera-edicion-mtn.xml").stat().st_size > 1000
    recortes = list(FIX.glob("recorte_*.png"))
    assert recortes and all(p.stat().st_size < 1_000_000 for p in recortes)
    # Ninguna prueba de la historia llama a red: este módulo no importa nada que lo haga.
    fuente = Path(__file__).read_text(encoding="utf-8")
    assert not re.search(r"^\s*(import|from)\s+(requests|urllib|httpx|socket)", fuente, re.M)

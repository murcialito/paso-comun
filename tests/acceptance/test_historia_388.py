"""Historia #388: licencia, vigencia y campos de `UsoDelSuelo` en REGISTRY (sin red).

Los criterios [integración] se verificaron contra la red el 2026-12-01; aquí se comprueba, sin red,
que REGISTRY.md y las fixtures grabadas lo recogen.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
REGISTRY = RAIZ / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
FIXTURES = RAIZ / "tests" / "fixtures" / "idem_planeamiento"
INICIO = (
    "#### Verificación de `UsoDelSuelo`: licencia, capa elegida, vigencia y campos (historia #388)"
)
AMBITO = ("28043", "28013", "28052", "28019", "28170", "28180", "28157")


def _seccion() -> str:
    texto = REGISTRY.read_text(encoding="utf-8")
    assert INICIO in texto
    return texto.split(INICIO, 1)[1].split("\n---\n", 1)[0]


def _recuentos() -> dict[str, dict[str, dict[str, int]]]:
    datos = json.loads((FIXTURES / "recuentos_por_municipio.json").read_text(encoding="utf-8"))
    return datos["recuentos"]  # type: ignore[no-any-return]


def test_ca1_licencia_y_atribucion_del_getcapabilities() -> None:
    """Dado el `GetCapabilities` de `https://idem.comunidad.madrid/geoidem/UsoDelSuelo/wfs`, cuando
    se lee, entonces REGISTRY.md recoge el texto literal de la licencia y la atribución, o declara
    que no es legible, con URL y fecha de consulta."""
    s = _seccion()
    assert (
        "https://idem.comunidad.madrid/geoidem/UsoDelSuelo/wfs?service=WFS&request=GetCapabilities"
        in s
    )
    assert "CC BY 4.0 Comunidad de Madrid" in s
    assert "2026-12-01" in s
    caps = (FIXTURES / "wfs_getcapabilities_recortado.xml").read_text(encoding="utf-8")
    assert "<ows:AccessConstraints>CC BY 4.0 Comunidad de Madrid</ows:AccessConstraints>" in caps
    assert "no se pudo leer" in s  # el canal ilegible (catálogo) se declara


def test_ca2_capas_por_municipio_y_eleccion() -> None:
    """Dadas `VPLA_V_CLASIFICACION` y `VPLA_V_CLASIFICACION_REF_25`, cuando se consultan los 7
    municipios del ámbito, entonces REGISTRY.md anota qué devuelve cada una (hoy `REF_25` no
    devuelve Colmenar por bbox ni por `CD_MUNICIPIO='043'`, aunque el 2026-10-16 sí) y la elección
    justificada."""
    s = _seccion()
    rec = _recuentos()
    for capa in ("VPLA_V_CLASIFICACION", "VPLA_V_CLASIFICACION_REF_25"):
        assert set(rec[capa]) == set(AMBITO)
    assert rec["VPLA_V_CLASIFICACION_REF_25"]["28043"]["features"] == 0
    assert rec["VPLA_V_CLASIFICACION"]["28043"]["features"] == 23
    for ine in AMBITO:
        assert f"| {ine} |" in s
        base = rec["VPLA_V_CLASIFICACION"][ine]["features"]
        ref = rec["VPLA_V_CLASIFICACION_REF_25"][ine]["features"]
        assert re.search(rf"\| {ine} \| \**{base}\** \| \**{ref}\** \|", s), ine
    assert "no devuelve Colmenar de Oreja" in s
    assert "2026-10-16" in s
    assert "Elección justificada" in s
    assert "Se elige la **base**" in s


def test_ca3_colmenar_instrumento_y_canales() -> None:
    """Dada Colmenar de Oreja, entonces REGISTRY.md anota el instrumento (Normas Subsidiarias,
    aprobación 1985-01-30, BOCM 1985-02-21), sus campos de fecha y si hay un plan especial de
    regularización posterior, citando el documento primario y los canales no legibles."""
    s = _seccion()
    for texto in (
        "NORMAS SUBSIDIARIAS",
        "1985-01-30",
        "1985-02-21",
        "1985-06-13",
        "`FC_AC`",
        "`FC_BOCM`",
        "`FC_BOE`",
    ):
        assert texto in s
    xml = (FIXTURES / "wfs_clasificacion_colmenar_sin_geometria.xml").read_text(encoding="utf-8")
    assert xml.count("<UsoDelSuelo:DS_DOCU>NORMAS SUBSIDIARIAS</UsoDelSuelo:DS_DOCU>") == 23
    assert xml.count("<UsoDelSuelo:FC_AC>1985-01-30Z</UsoDelSuelo:FC_AC>") == 23
    assert xml.count("<UsoDelSuelo:FC_BOCM>1985-02-21Z</UsoDelSuelo:FC_BOCM>") == 23
    assert "plan especial de regularización" in s
    assert "documento primario" in s
    assert "No localizado no significa que no exista" in s
    assert "404" in s  # canal no legible declarado


def test_ca4_fixture_campos_y_parcelaciones() -> None:
    """Una fixture mínima de respuesta real (tests sin red) fija los nombres de campo y el valor de
    las parcelaciones catalogadas («No urbanizable incluido en Catálogo de parcelaciones ilegales»),
    con el recuento por municipio."""
    xml = (FIXTURES / "wfs_clasificacion_colmenar_sin_geometria.xml").read_text(encoding="utf-8")
    campos = set(re.findall(r"<UsoDelSuelo:(\w+)>", xml))
    for c in (
        "CD_MUNICIPIO",
        "DS_MUNICIPIO",
        "DS_CLASIF_DET",
        "DS_CLASIF_GEN",
        "CD_SIGLAS",
        "FC_AC",
        "FC_BOCM",
        "FC_BOE",
        "DS_DOCU",
    ):
        assert c in campos
    valor = "No urbanizable incluido en Catalogo de parcelaciones ilegales"
    assert xml.count(f"<UsoDelSuelo:DS_CLASIF_DET>{valor}</UsoDelSuelo:DS_CLASIF_DET>") == 3
    rec = _recuentos()["VPLA_V_CLASIFICACION"]
    assert {ine: v["parcelaciones_catalogadas"] for ine, v in rec.items()} == {
        "28043": 3,
        "28013": 0,
        "28052": 0,
        "28019": 0,
        "28170": 0,
        "28180": 0,
        "28157": 0,
    }
    assert valor in _seccion()

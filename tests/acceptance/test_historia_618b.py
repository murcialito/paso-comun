"""Tests de aceptación de la historia #630: estado jurídico curado de Aranjuez (28013) con el
inventario de vías pecuarias de la Comunidad de Madrid como fuente (hija de #618, ADR 0113).

Todo sin red: la caché cruda de las fixtures de #36 (`real_layers`, la cadena `Ambito` de
#404/#469 y la de `discrepancias` de #399) y la hoja «Datos a mayo de 2026» de #604
(`tests/fixtures/inventario_vp_2023/inventario_vp_mayo_2026.xlsx`, leída con la stdlib).

Los tests leen el fichero **real** `curated/vias_pecuarias/28013/estado_juridico.json`.
"""

# ruff: noqa: E501  (las docstrings copian el criterio literal)

from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.cli import main as cli
from tests.acceptance import test_historia_399 as h399
from tests.acceptance.test_historia_404 import Ambito, _load
from tests.acceptance.test_historia_469 import _copy, _publish
from tests.acceptance.test_historia_618 import (
    DELIMITED_1944,
    INVENTORY_CITATION,
    INVENTORY_ID,
    INVENTORY_URL,
    MORA,
)
from tests.indicio_publication_support import indicio_publication_options
from tests.inventario_vp_support import contrast, read_inventory
from tests.legal_width_support import real_layers

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]
CURATED = ROOT / "curated" / "vias_pecuarias"
FILE_28013 = CURATED / "28013" / "estado_juridico.json"
PARTIAL_VIA = "Vereda del Vadillo de los Pastores o del Puente de Valdelascasas"
LEGAL_TEXT_WORDS = ("no existe", "no consta", "no figura", "carece", "inexistente")
ANEJOS = {
    "Descansadero-Abrevadero de Puente Largo",
    "Descansadero de la Fuente de la Reina",
    "Descansadero-Abrevadero Puente de Valdelascasas",
    "Abrevadero de Mazarabuzaque",
    "Descansadero Caz de las Aves",
    "Abrevadero-Descansadero",
}


# --- Ayudas y fixtures -----------------------------------------------------------------------


def _real() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(FILE_28013.read_text(encoding="utf-8"))
    return loaded


def _estado(capsys: pytest.CaptureFixture[str], cache: Path) -> tuple[int, str]:
    args = cli._build_parser().parse_args(
        [
            "estado-juridico-vias",
            "--municipio",
            "28013",
            "--curated",
            str(CURATED),
            "--cache",
            str(cache),
            "--sin-red",
        ]
    )
    code = int(args.func(args))
    out, _ = capsys.readouterr()
    return code, out


@pytest.fixture(scope="module")
def cache_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("cache630")
    real_layers(path)
    return path


@pytest.fixture(scope="module")
def ambito(tmp_path_factory: pytest.TempPathFactory) -> Ambito:
    return Ambito(tmp_path_factory.mktemp("h630"))


@pytest.fixture(scope="module")
def derived(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """`discrepancias` sobre las capas de #94, como en #399 y #618."""
    out = tmp_path_factory.mktemp("h630d") / "discrepancias"
    code = h399._run(
        ["discrepancias", "--municipio", h399.INE, "--entrada", str(h399.FIXTURES)]
        + ["--salida", str(out)]
    )
    assert code == 0
    indicio_publication_options(out / "publicable", h399.FIXTURES)
    return out


# --- CA1 ------------------------------------------------------------------------------------


def test_ca1_vias_de_aranjuez_salen_deslindadas_segun_el_inventario(
    cache_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado `curated/vias_pecuarias/28013/estado_juridico.json` con una disposición `inventario_comunidad` (URL de la hoja, fecha de extracción y licencia literal) y, por cada una de las 19 vías, su clasificación de 1935 y su deslinde de 1944 (2801309: deslinde `sin_tramo_asignado`), cuando se ejecuta `estado-juridico-vias --municipio 28013`, entonces las vías con deslinde total salen `deslindada` y 2801309 `deslinde_sin_tramo_asignado`, sin ninguna `sin_datos` ni huérfana.

    Interpretación aprobada por el fundador (2026-12-06, «Si a las dos preguntas si»): 2801309 tiene deslinde total de 1944 (`via_completa`; el parcial de 1972 sigue como acto aparte) y sale `deslindada`; los anejos quedan fuera del fichero.

    Aclaración de la PR: las seis filas 280130A–F (descansaderos y abrevaderos) son anejos (lugares asociados) para la IDEM, no vías. Curadas como vías salían huérfanas, así que no están en el fichero. Salen `sin_casar (anejo)` con estado `sin_datos`, como en #618 (el dominio no las cura por vía). Por eso este test comprueba las 13 vías y cuenta las 6 anejos aparte; el criterio literal «ninguna sin_datos» no se cumple para ellas (ver el comentario de la historia)."""
    code, out = _estado(capsys, cache_dir)
    assert code == 0, out
    assert "  fichero: sí" in out
    assert "deslindada=13 deslinde_sin_tramo_asignado=0 " in out
    assert "casada=13 ambigua=0 sin_casar=6 huerfana=0 " in out
    assert "  huerfana" not in out
    sin_datos = [line for line in out.splitlines() if ": sin_datos:" in line]
    assert len(sin_datos) == 6
    assert all("sin_casar (anejo:" in line for line in sin_datos)
    lines = {
        line.split("«", 1)[1].split("»", 1)[0]: line
        for line in out.splitlines()
        if line.startswith("  tramo ") and "«" in line
    }
    assert ": deslindada: " in lines[PARTIAL_VIA]
    assert ": deslindada: " in lines["Vereda de Mora"]
    assert ANEJOS <= set(lines)


# --- CA2 ------------------------------------------------------------------------------------


def test_ca2_contraste_con_la_hoja_del_inventario(cache_dir: Path) -> None:
    """CA2. Dado el test de contraste con la fixture de #604 (sin red), cuando se compara el fichero con la hoja, entonces coinciden `COD_VP`, fechas y la ausencia de boletín."""
    inventory = read_inventory()
    rows = [row for row in inventory.values() if row.ine == "28013"]
    assert len(rows) == 19
    # La hoja no da boletín para la clasificación ni para el deslinde de ninguna vía de Aranjuez.
    assert all(not row.bulletins() for row in rows)
    assert all(row.dates("clasificacion_aprobacion") == {date(1935, 9, 30)} for row in rows)
    assert all(row.dates("deslinde_total") == {date(1944, 10, 5)} for row in rows)
    # El fichero curado: una disposición de inventario y, aparte, las del BOCM histórico (#810);
    # los actos de inventario solo llevan las fechas de la hoja.
    doc = _real()
    assert [d["origen"] for d in doc["disposiciones"] if d["origen"] != "bocm_historico"] == [
        "inventario_comunidad"
    ]
    assert doc["disposiciones"][0]["id"] == INVENTORY_ID
    assert doc["disposiciones"][0]["url"] == INVENTORY_URL
    actos = [
        (a["tipo"], a["fecha"], a["disposicion"])
        for v in doc["vias"]
        for a in v["actos"]
        if a["disposicion"] == INVENTORY_ID
    ]
    assert {(tipo, fecha) for tipo, fecha, _ in actos} == {
        ("clasificacion", "1935-09-30"),
        ("deslinde_aprobado", "1944-10-05"),
        ("deslinde_aprobado", "1972-04-20"),  # 2801309: deslinde parcial, sin tramo asignado
    }
    assert {disposicion for _, _, disposicion in actos} == {INVENTORY_ID}
    # Contraste completo (todos los municipios curados) sin desacuerdos.
    assert contrast(CURATED, real_layers(cache_dir), inventory) == []


# --- CA3 ------------------------------------------------------------------------------------


def _resto_de_vias(publicado: Path) -> list[tuple[str, Any]]:
    """Estado jurídico de las vías que no son de Aranjuez, tal como se publica."""
    return [
        (v["id"], v["estado_juridico"])
        for v in _load(publicado / "vias.json")["vias"]
        if not v["id"].startswith("vp-28013")
    ]


def test_ca3_publicar_vias_y_discrepancias_con_aranjuez_curado(
    ambito: Ambito,
    derived: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA3. Dado `publicar-vias` y `publicar-discrepancias`, cuando se ejecutan con 28013 curado, entonces cada vía y cada indicio sobre ellas llevan el texto de inventario aprobado, y el `.procedencia.json` la disposición de inventario con su mención de fuente. Ningún otro municipio cambia."""
    raw, pub, curated = _copy(ambito, tmp_path / "vias")
    code, _, err = _publish(raw, pub, curated)
    assert code == 0, err
    names = {v["nombre"] for v in _real()["vias"]}
    routes = {
        item["estado_juridico"][0]["via"]: item["estado_juridico"][0]
        for item in _load(pub / "vias.json")["vias"]
        if item["id"].startswith("vp-28013") and item["estado_juridico"][0]["via"] in names
    }
    assert set(routes) == names
    for name, item in routes.items():
        expected = "deslindada"
        assert item["estado"] == expected, name
        assert item["actos"], name
        # Los actos `bocm_historico` (#810) citan su boletín, no el inventario.
        inventario = [a for a in item["actos"] if "BOCM" not in a["cita"]]
        assert inventario and all(a["url"] == INVENTORY_URL for a in inventario), name
        assert all(a["cita"] == INVENTORY_CITATION for a in inventario), name
    assert routes["Vereda de Mora"]["texto"] == DELIMITED_1944
    block = _load(pub / "vias.json.procedencia.json")["estado_juridico"]
    [inventory] = [d for d in block["disposiciones"] if d.get("origen") == "inventario_comunidad"]
    assert inventory["cita"] == INVENTORY_CITATION
    assert inventory["url"] == INVENTORY_URL
    assert inventory["mencion"].startswith("Comunidad de Madrid, Portal de Transparencia")
    assert "datos a mayo de 2026" in inventory["mencion"]
    # Ningún otro municipio cambia: sin el fichero de 28013, el resto de vías es idéntico.
    sin_28013 = tmp_path / "sin28013"
    raw2, pub2, curated2 = _copy(ambito, sin_28013)
    shutil.rmtree(curated2 / "28013")
    assert _publish(raw2, pub2, curated2)[0] == 0
    assert _resto_de_vias(pub) == _resto_de_vias(pub2)
    # Y el indicio sobre Vereda de Mora lleva el texto de inventario.
    base = tmp_path / "disc"
    curated_disc = base / "curated"
    shutil.copytree(CURATED, curated_disc)
    shutil.copytree(CURATED.parent / "bocm_historico", base / "bocm_historico")  # (#810)
    document_, _ = h399._publish_ok(derived, base, capsys, {"VP-2": MORA}, curated=curated_disc)
    texts = {
        item["texto"]
        for feature in document_["features"]
        for item in feature["properties"].get("estado_juridico", [])
        if item["via"] == "Vereda de Mora"
    }
    assert texts == {DELIMITED_1944}


# --- CA4 ------------------------------------------------------------------------------------


def test_ca4_todo_texto_de_aranjuez_nombra_el_inventario(ambito: Ambito, tmp_path: Path) -> None:
    """CA4. Dado cualquier texto publicado de Aranjuez, entonces nombra siempre el inventario como fuente y nunca afirma una ausencia ni da la vía por «deslindada» sin esa mención."""
    raw, pub, curated = _copy(ambito, tmp_path / "vias")
    assert _publish(raw, pub, curated)[0] == 0
    items = [
        item
        for via in _load(pub / "vias.json")["vias"]
        if via["id"].startswith("vp-28013")
        for item in via["estado_juridico"]
    ]
    assert items
    for item in items:
        texto = item["texto"]
        assert not any(word in texto.lower() for word in LEGAL_TEXT_WORDS), texto
        if item["estado"] != "sin_datos":
            assert "inventario de la Comunidad de Madrid" in texto, texto
            inventario = [a for a in item["actos"] if "BOCM" not in a["cita"]]  # (#810: aparte)
            assert all(a["url"] == INVENTORY_URL for a in inventario), item["via"]
        if item["estado"] == "deslindada":
            assert "según el inventario de la Comunidad de Madrid" in texto, texto

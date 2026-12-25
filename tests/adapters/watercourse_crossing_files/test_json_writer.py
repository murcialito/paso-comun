"""Escritor del fichero interno `cruce_cauce@1` (historia #1009, ADR 0169 §3)."""

import json
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.watercourse_crossing_files import (
    JsonWatercourseCrossingWriter,
    crossing_to_json_text,
)
from parcel_intel.domain.geometry import PolygonPart
from parcel_intel.domain.indicio_planning_context import LineAreaLengths
from parcel_intel.domain.watercourse_crossing import (
    WatercourseCrossingAssessment,
    WatercourseZone,
    WatercourseZones,
    classify_stretch,
)
from parcel_intel.ports.errors import WatercourseCrossingWriteError

SQUARE = PolygonPart(((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0), (0.0, 0.0)))
ZONES = WatercourseZones(
    "28043",
    (WatercourseZone("Río A", (SQUARE,)),),
    "b" * 64,
    "idee-watercourse",
    date(2026, 11, 29),
    "CC BY 4.0",
)
TODAY = date(2026, 12, 25)


def _assessment(
    code: str = "28043", tramo: str = "0123456789abcdef"
) -> WatercourseCrossingAssessment:
    stretches = (
        classify_stretch(tramo, 400.123456, LineAreaLengths((300.987654,), 300.987654), ZONES),
        classify_stretch("fedcba9876543210-2", 400.0, LineAreaLengths((1.0,), 1.0), ZONES),
        classify_stretch("aaaaaaaaaaaaaaaa", 0.0, None, ZONES),
    )
    return WatercourseCrossingAssessment(code, ZONES, "c" * 64, stretches)


def _bad_code() -> WatercourseCrossingAssessment:
    stretch = classify_stretch("0123456789abcdef", 10.0, None, None)
    return WatercourseCrossingAssessment("2804", None, "c" * 64, (stretch,))


def test_claves_cerradas_y_redondeo() -> None:
    document = json.loads(crossing_to_json_text(_assessment(), TODAY))
    assert set(document) == {
        "formato", "metodo", "municipio", "calculado_en", "umbrales", "capa",
        "huella_indicios", "recuento", "tramos",
    }  # fmt: skip
    assert document["umbrales"] == {
        "fraccion_minima": 0.5,
        "metros_minimos": 50.0,
        "banda_m": 150.0,
        "fraccion_banda_minima": 0.9,
        "longitud_minima_m": 100.0,
        "longitud_maxima_m": 1000.0,
        "validados": True,
        "nota": "valores validados por el fundador el 2026-12-25 (#1017)",
    }
    assert document["capa"] == {
        "estado": "publicada",
        "sha256": "b" * 64,
        "fuente": "idee-watercourse",
        "fecha_descarga": "2026-11-29",
        "licencia": "CC BY 4.0",
    }
    first, second, third = document["tramos"]
    assert first == {
        "tramo_id": "0123456789abcdef",
        "estado": "cruce_cauce",
        "motivo": None,
        "longitud_m": 400.12,
        "metros_dentro": 300.99,
        "fraccion": 0.7522,
        "cauce": "Río A",
        "tipo": "a_lo_largo",
        "metros_banda": 300.99,
    }
    assert "cauce" not in second and second["estado"] == "no"
    assert third["estado"] == "sin_datos" and third["metros_dentro"] is None
    assert document["recuento"] == {"cruce_cauce": 1, "no": 1, "sin_datos": 1}


def test_sin_capa_deja_capa_en_null() -> None:
    stretch = classify_stretch("0123456789abcdef", 100.0, None, None)
    assessment = WatercourseCrossingAssessment("28043", None, "c" * 64, (stretch,))
    document = json.loads(crossing_to_json_text(assessment, TODAY))
    assert document["capa"] is None
    assert document["recuento"] == {"cruce_cauce": 0, "no": 0, "sin_datos": 1}


def test_ids_invalidos_o_repetidos_no_se_escriben() -> None:
    with pytest.raises(WatercourseCrossingWriteError):
        crossing_to_json_text(_assessment(tramo="ti-0001"), TODAY)
    twice = WatercourseCrossingAssessment(
        "28043",
        ZONES,
        "c" * 64,
        (_assessment().stretches[0], _assessment().stretches[0]),
    )
    with pytest.raises(WatercourseCrossingWriteError):
        crossing_to_json_text(twice, TODAY)
    with pytest.raises(WatercourseCrossingWriteError):
        crossing_to_json_text(_bad_code(), TODAY)


def test_escribe_bytes_iguales_dos_veces(tmp_path: Path) -> None:
    writer = JsonWatercourseCrossingWriter(tmp_path / "out")
    assert writer.write([_assessment()], TODAY) == 1
    first = (tmp_path / "out" / "28043.json").read_bytes()
    writer.write([_assessment()], TODAY)
    assert (tmp_path / "out" / "28043.json").read_bytes() == first
    assert first.endswith(b"\n")
    assert list((tmp_path / "out").glob("*.tmp")) == []


def test_todo_o_nada_si_uno_no_vale(tmp_path: Path) -> None:
    writer = JsonWatercourseCrossingWriter(tmp_path / "out")
    with pytest.raises(WatercourseCrossingWriteError):
        writer.write([_assessment(), _bad_code()], TODAY)
    assert not (tmp_path / "out").exists()


def test_se_niega_a_escribir_bajo_site(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "site").mkdir()
    with pytest.raises(WatercourseCrossingWriteError):
        JsonWatercourseCrossingWriter(Path("site/datos/x")).write([_assessment()], TODAY)
    assert not (tmp_path / "site" / "datos").exists()

"""Escritor del informe interno de tramos de indicio (historia #458, ADR 0091)."""

import json
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.indicio_stretch_files.json_writer import (
    ALLOWED_KEYS,
    IndicioStretchFileError,
    JsonIndicioStretchWriter,
    check_document,
    report_to_json_text,
)
from parcel_intel.domain import indicio_stretches as st
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.strip_axis import AxisFailure, StripAxis

WORLD = (((-1e9, -1e9), (1e9, -1e9), (1e9, 1e9), (-1e9, 1e9)),)  # lo contiene todo

X, Y = 460000.0, 4436000.0
PROV = Provenance("idem", "https://example.invalid/idem", date(2026, 12, 1), "CC BY 4.0")
AXIS = StripAxis("vp-2804399", ((X, Y), (X + 100, Y)), 100.0, 2, 1, (12.345,), 210.0)


def report() -> st.MunicipalIndicioStretchReport:
    with_axis = st.compute_stretches(
        "a" * 16,
        "SOLAPE",
        "ign_red_transporte",
        (((X + 10, Y + 2), (X + 90, Y + 2)),),
        AXIS,
        20.0,
        "28043",
        ("28013", "28043"),
        WORLD,
    )
    without = st.without_axis(
        "b" * 16,
        "AUSENTE_EN_FUENTE",
        "catastro_vt",
        (((X, Y), (X, Y + 1)),),
        "vp-2804398",
        "sin_eje_no_ordenable",
        "ramificado",
    )
    return st.MunicipalIndicioStretchReport(
        "28043",
        "discrepancia_trazados@4",
        (with_axis, without),
        (AXIS, AxisFailure("vp-2804398", "ramificado")),
        (PROV,),
    )


def test_documento_determinista_y_con_su_forma(tmp_path: Path) -> None:
    writer = JsonIndicioStretchWriter(tmp_path)
    writer.write(report())
    first = (tmp_path / "28043.json").read_bytes()
    writer.write(report())
    assert (tmp_path / "28043.json").read_bytes() == first
    assert first.endswith(b"}\n")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["28043.json"]
    data = json.loads(first)
    assert data["metodo"] == "tramos_indicio@4" and data["metodo_eje"] == "eje_franja_voronoi@2"
    assert data["uso"] == "solo_uso_interno"
    assert data["procedencia_vias"] == [
        {
            "fuente": "idem",
            "url": "https://example.invalid/idem",
            "fecha_descarga": "2026-12-01",
            "licencia": "CC BY 4.0",
        }
    ]
    assert data["ejes"][0]["huecos_m"] == [12.35] and data["ejes"][1]["detalle"] == "ramificado"
    [tramo] = data["indicios"][0]["tramos"]
    assert (tramo["km_inicio"], tramo["km_fin"], tramo["muy_corto"]) == (10.0, 90.0, False)
    assert tramo["geometria"] == [[X + 10, Y], [X + 90, Y]]
    assert tramo["municipios_via"] == ["28013", "28043"]
    assert data["indicios"][1]["trozos"][0]["motivo"] == "indicio_sin_eje"
    assert data["resumen"] == {
        "indicios": 2,
        "con_eje": 1,
        "sin_eje": {"sin_eje_no_ordenable": 1},
        "tramos": 1,
        "muy_cortos": 0,
        "trozos": 2,
        "trozos_sin_tramo": {"indicio_sin_eje": 1},
        "tramos_descartados": 0,
        "vias_con_ejes_secundarios": 0,
        "ejes_secundarios": 0,
        "tramos_en_ejes_secundarios": 0,
    }
    assert [e["ejes_secundarios"] for e in data["ejes"]] == [[], []]
    assert tramo["eje"] == 0
    assert [i["tramos_descartados_km"] for i in data["indicios"]] == [[], []]
    assert data["umbrales"]["longitud_descarte_m"] == 10.0


def test_lista_blanca_y_barrera_de_referencias() -> None:
    document = json.loads(report_to_json_text(report()))
    check_document(document)
    with pytest.raises(IndicioStretchFileError, match="lista blanca"):
        check_document({**document, "titular": "x"})
    with pytest.raises(IndicioStretchFileError) as error:
        check_document({**document, "aviso": "28043A99109001"})
    assert "28043A99109001" not in str(error.value)
    assert "titular" not in ALLOWED_KEYS and "propietario" not in ALLOWED_KEYS


def test_no_escribe_si_falla_la_barrera(tmp_path: Path) -> None:
    bad = st.MunicipalIndicioStretchReport("28043", "1234567VK1234S", (), (), ())
    with pytest.raises(IndicioStretchFileError):
        JsonIndicioStretchWriter(tmp_path).write(bad)
    assert list(tmp_path.iterdir()) == []

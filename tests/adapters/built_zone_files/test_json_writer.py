"""Escritor del informe interno de zona edificada (historia #414)."""

import json
from datetime import date
from pathlib import Path

from parcel_intel.adapters.built_zone_files import JsonBuiltZoneWriter, report_to_json_text
from parcel_intel.domain.built_zone import (
    BUILT_ZONE_COMPLETENESS_NOTE,
    BuiltZoneAssessment,
    MunicipalBuiltZoneReport,
    StretchBuiltZone,
)
from parcel_intel.domain.provenance import Provenance, Redistribution

PROVENANCE = Provenance(
    "catastro_wfs_bu_edificios",
    "https://example.invalid/bu?bbox=1",
    date(2026, 11, 30),
    "INSPIRE",
    Redistribution.INTERNAL_ONLY,
)


def _report() -> MunicipalBuiltZoneReport:
    return MunicipalBuiltZoneReport(
        "28043",
        "zona_edificada@2",
        "discrepancia_trazados@1",
        2,
        (PROVENANCE,),
        3,
        1,
        (
            StretchBuiltZone(
                "0123456789abcdef", 0, BuiltZoneAssessment("si", 123.456, 101.004, None)
            ),
            StretchBuiltZone("0123456789abcdef", 1, BuiltZoneAssessment("no", 10.0, 0.0, None)),
            StretchBuiltZone(
                "fedcba9876543210", 0, BuiltZoneAssessment("sin_datos", 5.0, None, "tesela")
            ),
        ),
    )


def test_formato_cerrado_y_redondeo(tmp_path: Path) -> None:
    JsonBuiltZoneWriter(tmp_path / "salida").write(_report())
    path = tmp_path / "salida" / "28043.json"
    data = json.loads(path.read_text("utf-8"))
    assert data["resumen"] == {"si": 1, "no": 1, "sin_datos": 1}
    assert data["teselas"] == {"pedidas": 3, "sin_datos": 1}
    assert data["informe_discrepancias"] == {"criterio": "discrepancia_trazados@1", "indicios": 2}
    assert data["procedencia_construcciones"] == [
        {
            "fuente": "catastro_wfs_bu_edificios",
            "url": "https://example.invalid/bu?bbox=1",
            "fecha_descarga": "2026-11-30",
            "licencia": "INSPIRE",
            "redistribucion": "solo_uso_interno",
            "completitud": BUILT_ZONE_COMPLETENESS_NOTE,
        }
    ]
    first, _second, third = data["trozos"]
    assert (first["longitud_m"], first["metros_continuos_max_m"]) == (123.46, 101.0)
    assert (third["metros_continuos_max_m"], third["motivo"]) == (None, "tesela")
    assert path.read_text("utf-8").endswith("}\n")


def test_mismos_bytes_y_sin_temporales(tmp_path: Path) -> None:
    writer = JsonBuiltZoneWriter(tmp_path)
    writer.write(_report())
    first = (tmp_path / "28043.json").read_bytes()
    writer.write(_report())
    assert (tmp_path / "28043.json").read_bytes() == first
    assert first.decode("utf-8") == report_to_json_text(_report())
    assert [p.name for p in tmp_path.iterdir()] == ["28043.json"]

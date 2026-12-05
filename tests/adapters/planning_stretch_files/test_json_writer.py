"""Tests del escritor del informe interno de planeamiento por trozo (historia #415)."""

import json
from pathlib import Path

from parcel_intel.adapters.planning_stretch_files import (
    JsonPlanningStretchWriter,
    report_to_json_text,
)
from parcel_intel.domain.planning_stretch import (
    PLANNING_STRETCH_METHOD,
    MunicipalPlanningStretchReport,
    PlanningContextCategory,
    stretch_planning,
    stretch_planning_unavailable,
)
from tests.fixtures.planeamiento_trozos.escenario import IDEM

C = PlanningContextCategory
ID1 = "1111111111111111"


def _report() -> MunicipalPlanningStretchReport:
    return MunicipalPlanningStretchReport(
        municipality_code="28043",
        method=PLANNING_STRETCH_METHOD,
        discrepancy_criterion_id="discrepancia_trazados@1",
        indicio_count=1,
        layer_status="disponible",
        layer_reason=None,
        layer_polygon_count=3,
        layer_sha256="b" * 64,
        layer_provenance=IDEM,
        stretches=(
            stretch_planning(ID1, 0, 10.004, {C.SUELO_URBANO: 6.0012}),
            stretch_planning(ID1, 1, 5.0, {C.PARCELACION_CATALOGADA: 5.0}),
        ),
    )


def test_formato_y_redondeo() -> None:
    data = json.loads(report_to_json_text(_report()))
    first = data["trozos"][0]
    assert first["longitud_m"] == 10.0
    assert first["metros"]["suelo_urbano"] == 6.0
    assert first["metros"]["sin_clasificar"] == 4.0
    assert first["predominante"] == "suelo_urbano"
    assert data["indicios"] == [
        {
            "indicio": ID1,
            "trozos": 2,
            "longitud_m": 15.0,
            "metros": {
                "parcelacion_catalogada": 5.0,
                "suelo_urbano": 6.0,
                "suelo_urbanizable_sectorizado": 0.0,
                "suelo_urbanizable_sin_precisar": 0.0,
                "suelo_urbanizable_no_sectorizado": 0.0,
                "no_urbanizable": 0.0,
                "sin_clasificar": 4.0,
            },
        }
    ]
    assert data["resumen"]["predominante"]["parcelacion_catalogada"] == 1
    assert data["capa_planeamiento"]["sha256"] == "b" * 64
    assert data["uso"] == "solo_uso_interno"
    assert "lleva record_id" in data["aviso"]


def test_indicio_con_un_trozo_sin_datos_no_lleva_metros() -> None:
    report = _report()
    mixed = MunicipalPlanningStretchReport(
        **{
            **report.__dict__,
            "stretches": (
                report.stretches[0],
                stretch_planning_unavailable(ID1, 1, 5.0, "motivo"),
            ),
        }
    )
    data = json.loads(report_to_json_text(mixed))
    assert data["indicios"][0]["metros"] is None
    assert data["resumen"]["sin_datos"] == 1


def test_escritura_atomica_y_determinista(tmp_path: Path) -> None:
    writer = JsonPlanningStretchWriter(tmp_path / "salida")
    writer.write(_report())
    path = tmp_path / "salida" / "28043.json"
    first = path.read_bytes()
    writer.write(_report())
    assert path.read_bytes() == first
    assert first.endswith(b"\n")
    assert [p.name for p in (tmp_path / "salida").iterdir()] == ["28043.json"]

"""Tests del escritor del fichero interno de ocupación de la franja (historia #241)."""

import json
from dataclasses import replace
from pathlib import Path

import pydantic
import pytest

from parcel_intel.adapters.strip_occupation_files import (
    GeoJsonStripOccupationWriter,
    StripOccupationFileError,
    parse_occupation_file,
    report_to_geojson_text,
)
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.provenance import Redistribution
from parcel_intel.domain.strip_occupation import (
    NOTICE,
    OCCUPATION_METHOD,
    OCCUPATION_TEXT,
    MunicipalOccupationOutcome,
    MunicipalOccupationReport,
    OccupationAssessment,
    PieceOccupationResult,
    SigpacVersion,
    UseShare,
)
from tests.strip_occupation_support import SHA256, SIGPAC_PROVENANCE, square
from tests.width_signal_support import IDEM

INDICIO = OccupationAssessment(
    "indicio",
    agricultural_fraction=0.712345,
    non_agricultural_fraction=0.2,
    unclassified_fraction=0.05,
    uncovered_fraction=0.037655,
    agricultural_uses=(UseShare("TA", 0.5), UseShare("OV", 0.212345)),
    confidence="media",
)
SIN_INDICIO = OccupationAssessment("sin_indicio", 0.1, 0.9, 0.0, 0.0, (UseShare("TA", 0.1),))


def _piece(
    piece_id: str, assessment: OccupationAssessment, rings: int = 1
) -> PieceOccupationResult:
    geometry = Geometry(
        tuple(square(1000 * k, 0, 1000 * k + 100.004, 10) for k in range(rings)), 25830
    )
    return PieceOccupationResult(piece_id, "2804301", "Cañada sintética", geometry, assessment)


def _report(*pieces: PieceOccupationResult) -> MunicipalOccupationReport:
    return MunicipalOccupationReport(
        "28043",
        "evaluado",
        OCCUPATION_METHOD,
        (IDEM,),
        SigpacVersion(SIGPAC_PROVENANCE, "2025-12-15T15:00:00Z", SHA256),
        pieces,
    )


def test_solo_las_piezas_con_indicio_y_resumen_de_todas() -> None:
    report = _report(
        _piece("2804301", INDICIO, rings=2),
        _piece("2804302", SIN_INDICIO),
        _piece("2804303", OccupationAssessment("no_evaluable", reason="astilla")),
    )
    data = json.loads(report_to_geojson_text(report))
    assert [f["id"] for f in data["features"]] == ["2804301"]
    feature = data["features"][0]
    assert feature["geometry"]["type"] == "MultiPolygon"
    assert feature["geometry"]["coordinates"][0][0][2] == [100.0, 10.0]
    props = feature["properties"]
    assert props["fraccion_agricola"] == 0.7123
    assert props["usos"] == [
        {"codigo": "TA", "fraccion": 0.5},
        {"codigo": "OV", "fraccion": 0.2123},
    ]
    assert props["confianza"] == "media" and props["texto"] == OCCUPATION_TEXT
    collection = data["properties"]
    assert collection["resumen"] == {
        "piezas": 3,
        "indicio": 1,
        "sin_indicio": 1,
        "no_evaluable": 1,
        "alta": 0,
        "media": 1,
        "baja": 0,
        "histograma": [0, 1, 0, 0, 0, 0, 0, 1, 0, 0],
    }
    assert collection["procedencia_sigpac"]["sha256"] == SHA256
    assert collection["procedencia_sigpac"]["version"] == "2025-12-15T15:00:00Z"
    assert collection["redistribucion"] == "solo_uso_interno"
    assert collection["aviso"] == NOTICE
    parse_occupation_file(report_to_geojson_text(report))


def test_evaluado_sin_indicios_se_escribe_con_cero_features() -> None:
    data = json.loads(report_to_geojson_text(_report(_piece("2804302", SIN_INDICIO))))
    assert data["features"] == []
    assert data["properties"]["resumen"]["piezas"] == 1


@pytest.mark.parametrize("outcome", ["sin_vias", "sin_datos"])
def test_no_escribe_informes_no_evaluados(outcome: MunicipalOccupationOutcome) -> None:
    report = MunicipalOccupationReport("28043", outcome, OCCUPATION_METHOD, (), None, ())
    with pytest.raises(StripOccupationFileError):
        report_to_geojson_text(report)


def test_rechaza_procedencia_sigpac_publicable() -> None:
    report = _report(_piece("2804301", INDICIO))
    assert report.sigpac is not None
    public = replace(
        report,
        sigpac=replace(
            report.sigpac,
            provenance=replace(SIGPAC_PROVENANCE, redistribution=Redistribution.PUBLIC),
        ),
    )
    with pytest.raises(StripOccupationFileError):
        report_to_geojson_text(public)


def test_escribe_atomico_y_reproducible(tmp_path: Path) -> None:
    report = _report(_piece("2804301", INDICIO))
    writer = GeoJsonStripOccupationWriter(tmp_path)
    writer.write(report)
    first = (tmp_path / "28043.geojson").read_bytes()
    writer.write(report)
    assert (tmp_path / "28043.geojson").read_bytes() == first
    assert sorted(p.name for p in tmp_path.iterdir()) == ["28043.geojson"]


def test_el_esquema_rechaza_propiedades_fuera_de_la_lista_blanca() -> None:
    data = json.loads(report_to_geojson_text(_report(_piece("2804301", INDICIO))))
    data["features"][0]["properties"]["record_number"] = 7
    with pytest.raises(pydantic.ValidationError):
        parse_occupation_file(json.dumps(data))
    data = json.loads(report_to_geojson_text(_report(_piece("2804301", INDICIO))))
    data["properties"]["titular"] = "x"
    with pytest.raises(pydantic.ValidationError):
        parse_occupation_file(json.dumps(data))

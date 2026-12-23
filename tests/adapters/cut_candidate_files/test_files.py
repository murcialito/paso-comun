"""Tests unitarios del escritor y el lector de candidatos a corte (historia #128)."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.cut_candidate_files import (
    GeoJsonCutCandidateReader,
    GeoJsonCutCandidateWriter,
)
from parcel_intel.ports.errors import CutCandidateFileError
from tests.adapters.cut_candidate_files.support import sample_report


def test_codigo_ine_invalido_es_value_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="5 dígitos"):
        GeoJsonCutCandidateReader(tmp_path).get_report("../x")


def test_feature_con_id_distinto_de_candidate_id_es_error(tmp_path: Path) -> None:
    GeoJsonCutCandidateWriter(tmp_path).write(sample_report())
    path = tmp_path / "28043.geojson"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["features"][0]["id"] = "ffffffffffffffff"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(CutCandidateFileError, match="candidate_id"):
        GeoJsonCutCandidateReader(tmp_path).get_report("28043")


def test_clave_desconocida_es_error_no_none(tmp_path: Path) -> None:
    GeoJsonCutCandidateWriter(tmp_path).write(sample_report())
    path = tmp_path / "28043.geojson"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["properties"]["propietario"] = "x"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(CutCandidateFileError):
        GeoJsonCutCandidateReader(tmp_path).get_report("28043")


def test_existencia_previa_vale_en_una_senal_pero_no_como_condicion(tmp_path: Path) -> None:
    # Historia #218 (ADR 0062): `existencia_previa` es una corroboración, nunca una condición.
    GeoJsonCutCandidateWriter(tmp_path).write(sample_report())
    path = tmp_path / "28043.geojson"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["features"][0]["properties"]["condiciones"] = ["existencia_previa"]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(CutCandidateFileError):
        GeoJsonCutCandidateReader(tmp_path).get_report("28043")

    data["features"][0]["properties"]["condiciones"] = ["dentro_de_cierre"]
    data["features"][0]["properties"]["senales"][0]["senal"]["condicion"] = "existencia_previa"
    path.write_text(json.dumps(data), encoding="utf-8")
    # Una señal de corroboración como única señal: la entidad lo rechaza al leer.
    with pytest.raises(CutCandidateFileError):
        GeoJsonCutCandidateReader(tmp_path).get_report("28043")


def test_el_lector_de_anteriores_acepta_otro_criterio_y_el_normal_lo_rechaza(
    tmp_path: Path,
) -> None:
    from dataclasses import replace

    from parcel_intel.adapters.cut_candidate_files import GeoJsonCutCandidateReader
    from parcel_intel.adapters.cut_candidate_files.geojson_reader import OTHER_CRITERION_MESSAGE
    from parcel_intel.adapters.cut_candidate_files.geojson_writer import report_to_geojson_text

    report = replace(sample_report(), discrepancy_criterion_id="discrepancia_trazados v3")
    (tmp_path / "28043.geojson").write_text(report_to_geojson_text(report), encoding="utf-8")
    anterior = GeoJsonCutCandidateReader(tmp_path, accept_other_criterion=True)
    read = anterior.get_report("28043")
    assert read is not None
    assert read.discrepancy_criterion_id == "discrepancia_trazados v3"
    with pytest.raises(CutCandidateFileError) as error:
        GeoJsonCutCandidateReader(tmp_path).get_report("28043")
    assert error.value.detail == OTHER_CRITERION_MESSAGE

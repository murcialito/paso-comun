"""Lector del informe interno de zona edificada (historia #416): ida y vuelta con el escritor."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.built_zone_files import JsonBuiltZoneWriter
from parcel_intel.adapters.built_zone_files.json_reader import JsonBuiltZoneReader
from parcel_intel.ports.errors import BuiltZoneFileUnreadableError
from tests.adapters.built_zone_files.test_json_writer import _report


def test_ida_y_vuelta_con_el_escritor(tmp_path: Path) -> None:
    report = _report()
    JsonBuiltZoneWriter(tmp_path).write(report)
    read = JsonBuiltZoneReader(tmp_path).get_report("28043")
    assert read is not None
    assert read.method == report.method
    assert read.discrepancy_criterion_id == report.discrepancy_criterion_id
    assert read.construction_provenance == report.construction_provenance
    assert [(s.record_id, s.piece_index, s.assessment.mark) for s in read.stretches] == [
        (s.record_id, s.piece_index, s.assessment.mark) for s in report.stretches
    ]
    assert read.stretches[0].assessment.length_m == 123.46  # el escritor redondea a 0,01 m
    assert read.stretches[2].assessment.reason == "tesela"


def test_sin_fichero_es_none(tmp_path: Path) -> None:
    assert JsonBuiltZoneReader(tmp_path).get_report("28043") is None


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(extra=1),
        lambda d: d["trozos"][0].update(zona_edificada="quizas"),
        lambda d: d["trozos"][0].update(metros_continuos_max_m=1.0),  # «si» con racha < 100
        lambda d: d.pop("teselas"),
    ],
)
def test_fuera_de_forma_falla_sin_valores(tmp_path: Path, change: object) -> None:
    JsonBuiltZoneWriter(tmp_path).write(_report())
    path = tmp_path / "28043.json"
    document = json.loads(path.read_text("utf-8"))
    change(document)  # type: ignore[operator]
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(BuiltZoneFileUnreadableError) as error:
        JsonBuiltZoneReader(tmp_path).get_report("28043")
    assert "0123456789abcdef" not in str(error.value)


def test_no_json_falla(tmp_path: Path) -> None:
    (tmp_path / "28043.json").write_text("{no", encoding="utf-8")
    with pytest.raises(BuiltZoneFileUnreadableError):
        JsonBuiltZoneReader(tmp_path).get_report("28043")

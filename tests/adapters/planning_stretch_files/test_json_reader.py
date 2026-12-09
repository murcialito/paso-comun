"""Lector del informe interno de planeamiento por trozo y sha256 de la capa (historia #416)."""

import hashlib
import json
from pathlib import Path

import pytest

from parcel_intel.adapters.planning_stretch_files import JsonPlanningStretchWriter
from parcel_intel.adapters.planning_stretch_files.json_reader import JsonPlanningStretchReader
from parcel_intel.adapters.planning_stretch_files.layer_digest import FilePlanningLayerDigest
from parcel_intel.domain.planning_stretch import (
    PlanningContextCategory,
    stretch_planning_unavailable,
)
from parcel_intel.ports.errors import PlanningStretchFileUnreadableError
from tests.adapters.planning_stretch_files.test_json_writer import ID1, _report


def test_ida_y_vuelta_con_el_escritor(tmp_path: Path) -> None:
    report = _report()
    JsonPlanningStretchWriter(tmp_path).write(report)
    read = JsonPlanningStretchReader(tmp_path).get_report("28043")
    assert read is not None
    assert read.layer_sha256 == report.layer_sha256
    assert read.layer_provenance == report.layer_provenance
    assert [s.predominant for s in read.stretches] == [
        PlanningContextCategory.SUELO_URBANO,
        PlanningContextCategory.PARCELACION_CATALOGADA,
    ]
    assert read.stretches[0].length_m == 10.0


def test_sin_datos_y_sin_fichero(tmp_path: Path) -> None:
    report = _report()
    unavailable = type(report)(
        **{
            **report.__dict__,
            "stretches": (stretch_planning_unavailable(ID1, 0, 3.0, "sin capa"),),
        }
    )
    JsonPlanningStretchWriter(tmp_path).write(unavailable)
    read = JsonPlanningStretchReader(tmp_path).get_report("28043")
    assert read is not None and read.stretches[0].status == "sin_datos"
    assert JsonPlanningStretchReader(tmp_path).get_report("28045") is None


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(extra=1),
        lambda d: d["trozos"][0].update(predominante="otra"),
        lambda d: d["trozos"][0]["metros"].pop("suelo_urbano"),
        lambda d: d["capa_planeamiento"].update(sha256="nohex"),
    ],
)
def test_fuera_de_forma_falla(tmp_path: Path, change: object) -> None:
    JsonPlanningStretchWriter(tmp_path).write(_report())
    path = tmp_path / "28043.json"
    document = json.loads(path.read_text("utf-8"))
    change(document)  # type: ignore[operator]
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(PlanningStretchFileUnreadableError) as error:
        JsonPlanningStretchReader(tmp_path).get_report("28043")
    assert ID1 not in str(error.value)


def test_digest_de_los_bytes_de_la_capa(tmp_path: Path) -> None:
    digest = FilePlanningLayerDigest(tmp_path)
    assert digest.sha256("28043") is None
    (tmp_path / "28043.geojson").write_bytes(b'{"type": "FeatureCollection"}')
    assert digest.sha256("28043") == hashlib.sha256(b'{"type": "FeatureCollection"}').hexdigest()

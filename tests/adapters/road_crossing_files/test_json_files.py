import json
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.road_crossing_files.json_reader import JsonRoadCrossingReader
from parcel_intel.adapters.road_crossing_files.json_writer import (
    JsonRoadCrossingWriter,
    report_to_json_text,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.road_crossing import (
    MunicipalRoadCrossingReport,
    stretch_road_crossing,
    stretch_road_crossing_unavailable,
)
from parcel_intel.ports.errors import RoadCrossingFileUnreadableError

REPORT = MunicipalRoadCrossingReport(
    method="red_ign_trozo@1",
    municipality_code="28043",
    discrepancy_criterion_id="discrepancia_trazados@5",
    layer_sha256="a" * 64,
    layer_provenance=Provenance(
        "ign", "https://x.invalid", date(2026, 12, 1), "CC BY 4.0", Redistribution.PUBLIC
    ),
    islands_by_radius=(("0-20", 1), ("20-40", 0), ("40-60", 2)),
    stretches=(
        stretch_road_crossing("a" * 16, 0, 60.0, [(6.0, 54.0)], False),
        stretch_road_crossing("b" * 16, 0, 20.0, [], True),
        stretch_road_crossing_unavailable("c" * 16, 1, 5.0, "motivo"),
    ),
    layer_attribution="IGN",
)


def test_ida_y_vuelta_y_bytes_estables(tmp_path: Path) -> None:
    writer = JsonRoadCrossingWriter(tmp_path)
    writer.write(REPORT)
    first = (tmp_path / "28043.json").read_bytes()
    writer.write(REPORT)
    assert (tmp_path / "28043.json").read_bytes() == first
    assert JsonRoadCrossingReader(tmp_path).get_report("28043") == REPORT
    assert not list(tmp_path.glob("*.tmp"))


def test_sin_fichero_es_none(tmp_path: Path) -> None:
    assert JsonRoadCrossingReader(tmp_path).get_report("28043") is None


@pytest.mark.parametrize("change", ["metodo", "clave_extra", "ilegible"])
def test_lector_estricto(tmp_path: Path, change: str) -> None:
    data = json.loads(report_to_json_text(REPORT))
    text: str
    if change == "metodo":
        data["metodo"] = "otro@1"
        text = json.dumps(data)
    elif change == "clave_extra":
        data["extra"] = 1
        text = json.dumps(data)
    else:
        text = "{"
    (tmp_path / "28043.json").write_text(text, encoding="utf-8")
    with pytest.raises(RoadCrossingFileUnreadableError):
        JsonRoadCrossingReader(tmp_path).get_report("28043")

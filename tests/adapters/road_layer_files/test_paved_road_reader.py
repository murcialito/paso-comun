import json
from pathlib import Path

import pytest

from parcel_intel.adapters.road_layer_files.paved_road_reader import GeoJsonPavedRoadReader
from parcel_intel.ports.errors import PavedRoadLayerInvalidError

PROV = {
    "fuente": "ign",
    "url": "https://x.invalid",
    "fecha_descarga": "2026-12-01",
    "licencia": "CC BY 4.0",
}


def _write(tmp_path: Path, **over: object) -> None:
    doc: dict[str, object] = {
        "type": "FeatureCollection",
        "properties": {
            "fuente": "ign_red_transporte",
            "municipio": "28043",
            "procedencia": PROV,
            "atribucion": "IGN",
        },
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": [[0, 0, 5], [1, 1, 5]]},
                "properties": {"fictitious": True},
            },
            {
                "type": "Feature",
                "geometry": {
                    "type": "MultiLineString",
                    "coordinates": [[[0, 0], [2, 2]], [[3, 3], [4, 4]]],
                },
                "properties": {},
            },
        ],
    }
    doc.update(over)
    (tmp_path / "28043.geojson").write_text(json.dumps(doc), encoding="utf-8")


def test_lee_todos_los_tramos_ficticios_incluidos(tmp_path: Path) -> None:
    _write(tmp_path)
    reader = GeoJsonPavedRoadReader(tmp_path)
    snap = reader.read("28043")
    assert snap is not None and len(snap.lines) == 3
    assert snap.sha256 == reader.sha256("28043") and snap.attribution == "IGN"


def test_sin_fichero_es_none(tmp_path: Path) -> None:
    reader = GeoJsonPavedRoadReader(tmp_path)
    assert reader.read("28043") is None and reader.sha256("28043") is None


def test_fichero_ilegible_o_de_otro_municipio(tmp_path: Path) -> None:
    (tmp_path / "28043.geojson").write_text("no json", encoding="utf-8")
    with pytest.raises(PavedRoadLayerInvalidError):
        GeoJsonPavedRoadReader(tmp_path).read("28043")
    _write(tmp_path, properties={"fuente": "x", "municipio": "28001", "procedencia": PROV})
    with pytest.raises(PavedRoadLayerInvalidError):
        GeoJsonPavedRoadReader(tmp_path).read("28043")

"""Índice y colección vacía (historia #416, ADR 0128 §4): sin entrada, sin fallo."""

import json
from pathlib import Path

from parcel_intel.adapters.published_layers.index import read_existing_entries


def test_coleccion_vacia_no_tiene_entrada(tmp_path: Path) -> None:
    layer = tmp_path / "discrepancias"
    layer.mkdir()
    (layer / "28043.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": []}), encoding="utf-8"
    )
    assert read_existing_entries(tmp_path, set()) == []

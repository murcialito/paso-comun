"""Tests del lector de geometría métrica de las capas de trazados publicadas (historia #292)."""

import json
import math
import shutil
from pathlib import Path

import pytest

from parcel_intel.adapters.published_layers.projection import to_lonlat, to_metric
from parcel_intel.adapters.published_layers.trail_geometry_source import (
    PublishedTrailGeometrySource,
)
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry
from parcel_intel.domain.kit_campo import forbidden_property_keys
from parcel_intel.ports.published_trail_layers import PublishedLayerFileError

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures/inventario_conexiones/sintetico"


def test_to_metric_ida_y_vuelta() -> None:
    points = ((460000.0, 4435000.0), (470123.4, 4440987.6))
    back = to_metric(tuple((p[0], p[1]) for p in to_lonlat(points)))
    for (x, y), (bx, by) in zip(points, back, strict=True):
        assert math.hypot(x - bx, y - by) < 0.2
    assert to_metric(()) == ()


def test_lee_la_fixture_sintetica() -> None:
    source = PublishedTrailGeometrySource(FIXTURE)
    livestock = source.read("vias_pecuarias", "28999")
    network = source.read("camino_actual", "28999")
    assert livestock is not None and network is not None
    assert [e.identifier for e in livestock] == ["28999-01", "28999-02"]
    assert all(isinstance(e.shape, Geometry) and e.shape.srid == 25830 for e in livestock)
    assert all(isinstance(e.shape, MultiLineGeometry) for e in network)
    assert [e.name for e in network] == [None, None]
    assert source.read("vias_pecuarias", "28000") is None


def test_falta_la_procedencia(tmp_path: Path) -> None:
    root = tmp_path / "datos"
    shutil.copytree(FIXTURE, root)
    (root / "camino_actual" / "28999.geojson.procedencia.json").unlink()
    with pytest.raises(PublishedLayerFileError, match="falta"):
        PublishedTrailGeometrySource(root).read("camino_actual", "28999")


def test_tipo_vacio_no_vale(tmp_path: Path) -> None:
    root = tmp_path / "datos"
    shutil.copytree(FIXTURE, root)
    path = root / "vias_pecuarias" / "28999.geojson"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["features"][0]["properties"]["tipo"] = "  "
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(PublishedLayerFileError, match="«tipo»"):
        PublishedTrailGeometrySource(root).read("vias_pecuarias", "28999")


def test_forbidden_property_keys_es_publica_y_anidada() -> None:
    assert forbidden_property_keys({"a": [{"NIF": 1}], "Dueño": 2, "nombre": "x"}) == [
        "NIF",
        "Dueño",
    ]

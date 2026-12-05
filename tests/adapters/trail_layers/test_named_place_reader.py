"""Lector de la capa derivada del NGBE (historia #632). Datos SINTÉTICOS."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.road_layer_files.named_place_writer import GeoJsonNamedPlaceLayerWriter
from parcel_intel.adapters.trail_layers import (
    GeoJsonNamedPlaceLayerReader,
    NamedPlaceLayerFormatError,
)
from parcel_intel.application.build_municipal_named_place_layers import (
    BuildMunicipalNamedPlaceLayersUseCase,
)
from parcel_intel.domain.named_place import NAMED_PLACE_METHOD
from parcel_intel.ports.errors import NamedPlaceLayerUnavailableError
from tests.named_place_support import (
    INE,
    TRAIL_Y,
    FakeBoundaries,
    FakeNamedPlaces,
    both_layers,
    record,
)


def _write(directory: Path) -> Path:
    use_case = BuildMunicipalNamedPlaceLayersUseCase(
        FakeBoundaries(),
        FakeNamedPlaces([record("7", "Fuente del Tío Prueba", 469500.0, TRAIL_Y + 5)]),
        both_layers(),
    )
    return GeoJsonNamedPlaceLayerWriter(directory).write(use_case.execute([INE])[0])


def test_lee_lo_que_escribe_631(tmp_path: Path) -> None:
    _write(tmp_path)
    layer = GeoJsonNamedPlaceLayerReader(tmp_path).get_layer(INE)
    assert layer.municipality_code == INE and layer.method == NAMED_PLACE_METHOD
    (point,) = layer.points
    assert point.identifier == "7" and point.subtype == "fuente"
    assert point.distance_m == 5.0
    assert "Tío" not in repr(layer)


def test_ausente_es_no_disponible(tmp_path: Path) -> None:
    with pytest.raises(NamedPlaceLayerUnavailableError):
        GeoJsonNamedPlaceLayerReader(tmp_path).get_layer(INE)
    with pytest.raises(ValueError, match="5 dígitos"):
        GeoJsonNamedPlaceLayerReader(tmp_path).get_layer("1")


@pytest.mark.parametrize(
    "mutation",
    [
        lambda d: d["features"][0]["properties"].update({"etiqueta": "x"}),
        lambda d: d["features"][0].update({"extra": 1}),
        lambda d: d["properties"].update({"propietario": "x"}),
        lambda d: d["features"][0]["geometry"].update({"type": "LineString"}),
        lambda d: d["features"][0]["geometry"].update({"coordinates": [1.0, 2.0, 3.0]}),
        lambda d: d["features"][0].update({"id": "a1"}),
        lambda d: d["features"].append(d["features"][0]),
        lambda d: d["properties"].update({"umbral_validado": True}),
        lambda d: d["properties"].update({"umbral_m": 0}),
        lambda d: d["properties"].update({"aviso": "otro"}),
        lambda d: d["properties"].update({"municipio": "28013"}),
        lambda d: d["properties"]["procedencia"].update({"fuente": "otra"}),
        lambda d: d["properties"]["procedencia"].update({"licencia": "otra"}),
        lambda d: d["properties"]["procedencia"].update({"redistribucion": "solo_uso_interno"}),
        lambda d: d["crs"]["properties"].update({"name": "urn:ogc:def:crs:EPSG::4326"}),
        lambda d: d["features"][0]["properties"].update({"subtipo": "estanque"}),
        lambda d: d["features"][0]["properties"].update({"codigo_ngbe": "9.9"}),
    ],
)
def test_lo_que_no_vale_falla_sin_repetir_valores(tmp_path: Path, mutation: object) -> None:
    path = _write(tmp_path)
    document = json.loads(path.read_text(encoding="utf-8"))
    assert callable(mutation)
    mutation(document)
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(NamedPlaceLayerFormatError) as error:
        GeoJsonNamedPlaceLayerReader(tmp_path).get_layer(INE)
    assert "Tío" not in str(error.value)
    assert str(error.value.path) == str(path)


def test_json_ilegible_es_fallo(tmp_path: Path) -> None:
    (tmp_path / f"{INE}.geojson").write_text("{", encoding="utf-8")
    with pytest.raises(NamedPlaceLayerFormatError, match="ilegible"):
        GeoJsonNamedPlaceLayerReader(tmp_path).get_layer(INE)

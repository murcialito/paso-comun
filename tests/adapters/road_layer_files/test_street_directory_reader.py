"""Lector de la capa interna de caminos del callejero (historia #625): inverso del escritor."""

import json
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.road_layer_files.street_directory_reader import (
    READ_FEATURE_PROPERTIES,
    GeoJsonStreetRoadLayerReader,
)
from parcel_intel.adapters.road_layer_files.street_directory_writer import (
    FEATURE_PROPERTIES,
    GeoJsonStreetRoadLayerWriter,
)
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.road_name import RoadCriterion
from parcel_intel.domain.street_directory import (
    MunicipalStreetRoadLayer,
    StreetDirectoryRoad,
    StreetRoad,
)
from parcel_intel.ports.errors import StreetRoadLayerInvalidError, StreetRoadLayerUnavailableError
from tests.indicio_publication_support import empty_street_road_layer

LINE = MultiLineGeometry((((465000.0, 4440000.0), (465100.0, 4440000.0)),), 25830)


def _write(tmp_path: Path) -> Path:
    empty = empty_street_road_layer("28043")
    roads = tuple(
        StreetRoad(
            StreetDirectoryRoad(cdvial, "Cmno", name, "28043", LINE),
            RoadCriterion.TYPE_AND_NAME,
            LINE,
            100.0,
        )
        for cdvial, name in (("04300001", "Camino Uno"), ("04300002", "Camino Dos"))
    )
    layer = MunicipalStreetRoadLayer(
        empty.municipality, roads, empty.provenance, empty.source_sha256, empty.data_date, 2, 0, 0
    )
    return GeoJsonStreetRoadLayerWriter(tmp_path).write(layer)


def test_lee_lo_que_escribe_el_escritor(tmp_path: Path) -> None:
    _write(tmp_path)
    snapshot = GeoJsonStreetRoadLayerReader(tmp_path).read("28043")
    assert [r.cdvial for r in snapshot.roads] == ["04300001", "04300002"]
    assert snapshot.roads[1].name == "Camino Dos"
    assert snapshot.roads[0].criterion is RoadCriterion.TYPE_AND_NAME
    assert snapshot.roads[0].geometry == LINE
    assert snapshot.provenance.license == "CC BY 4.0 Comunidad de Madrid"
    assert snapshot.data_date == "2026-01-28T15:00:00Z" and snapshot.source_sha256 == "e" * 64
    assert READ_FEATURE_PROPERTIES == FEATURE_PROPERTIES


def test_sin_fichero(tmp_path: Path) -> None:
    with pytest.raises(StreetRoadLayerUnavailableError):
        GeoJsonStreetRoadLayerReader(tmp_path).read("28043")


def _mutated(tmp_path: Path, change: Any) -> GeoJsonStreetRoadLayerReader:
    path = _write(tmp_path)
    document = json.loads(path.read_text(encoding="utf-8"))
    change(document)
    path.write_text(json.dumps(document), encoding="utf-8")
    return GeoJsonStreetRoadLayerReader(tmp_path)


def _set(path: list[Any], value: object) -> Any:
    def change(document: Any) -> None:
        target = document
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value

    return change


@pytest.mark.parametrize(
    ("path", "value", "where"),
    [
        (["properties", "fuente"], "otra", "properties.fuente"),
        (["properties", "metodo", "id"], "otro@1", "properties.metodo.id"),
        (["properties", "procedencia", "licencia"], "SECRETO", "licencia"),
        (["properties", "procedencia", "atribucion"], "SECRETO", "atribucion"),
        (["features", 0, "properties", "cdvial"], "SECRETO", "features[0].properties.cdvial"),
        (["features", 0, "id"], "28043-SECRETO", "features[0].id"),
        (["features", 1, "properties", "cdvial"], "04300001", "features[1]"),
        (["features", 0, "properties", "propietario"], "SECRETO", "features"),
        (["features", 0, "geometry", "coordinates"], [[[1.0, 2.0]]], "features[0].geometry"),
        (["crs", "properties", "name"], "EPSG:4326", "crs"),
    ],
)
def test_fichero_no_valido_sin_repetir_el_valor(
    tmp_path: Path, path: list[Any], value: object, where: str
) -> None:
    reader = _mutated(tmp_path, _set(path, value))
    with pytest.raises(StreetRoadLayerInvalidError) as error:
        reader.read("28043")
    assert where in error.value.reason
    assert "SECRETO" not in str(error.value) and not error.value.other_municipality


def test_de_otro_municipio(tmp_path: Path) -> None:
    reader = _mutated(tmp_path, _set(["properties", "municipio"], "28045"))
    with pytest.raises(StreetRoadLayerInvalidError) as error:
        reader.read("28043")
    assert error.value.other_municipality


def test_json_ilegible(tmp_path: Path) -> None:
    (tmp_path / "28043.geojson").write_text("{roto", encoding="utf-8")
    with pytest.raises(StreetRoadLayerInvalidError, match="JSON ilegible"):
        GeoJsonStreetRoadLayerReader(tmp_path).read("28043")

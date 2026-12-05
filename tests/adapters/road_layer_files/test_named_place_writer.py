import json
from pathlib import Path

import pytest

from parcel_intel.adapters.road_layer_files.named_place_writer import (
    FEATURE_PROPERTIES,
    GeoJsonNamedPlaceLayerWriter,
    NamedPlaceFileError,
    layer_to_geojson_text,
)
from parcel_intel.application.build_municipal_named_place_layers import (
    BuildMunicipalNamedPlaceLayersUseCase,
)
from parcel_intel.domain.named_place import DISCARD_REASONS, MunicipalNamedPlaceLayer
from tests.named_place_support import (
    INE,
    TRAIL_Y,
    FakeBoundaries,
    FakeNamedPlaces,
    both_layers,
    ngbe_provenance,
    record,
)


def _layer(*labels: str, license_: str | None = "CC BY 4.0") -> MunicipalNamedPlaceLayer:
    records = [
        record(str(i + 1), label, 469500.0 + i, TRAIL_Y + 10) for i, label in enumerate(labels)
    ]
    use_case = BuildMunicipalNamedPlaceLayersUseCase(
        FakeBoundaries(),
        FakeNamedPlaces(records, number_matched=7, provenance=ngbe_provenance(license_)),
        both_layers(),
    )
    return use_case.execute([INE])[0]


def test_escribe_solo_la_lista_blanca_y_nunca_la_etiqueta(tmp_path: Path) -> None:
    layer = _layer("Fuente del Tío Prueba", "Pozo Seco")
    path = GeoJsonNamedPlaceLayerWriter(tmp_path).write(layer)

    text = path.read_text(encoding="utf-8")
    assert path.name == f"{INE}.geojson"
    assert "Tío" not in text and "Pozo Seco" not in text
    document = json.loads(text)
    assert [f["id"] for f in document["features"]] == ["1", "2"]
    for feature in document["features"]:
        assert set(feature["properties"]) == FEATURE_PROPERTIES
        assert feature["geometry"]["type"] == "Point"
        assert feature["properties"]["distancia_m"] == 10.0
    properties = document["properties"]
    assert properties["umbral_validado"] is False
    assert properties["number_matched"] == 7 and properties["devueltas"] == 2
    assert list(properties["descartes"]) == sorted(DISCARD_REASONS)  # claves ordenadas
    assert set(properties["descartes"]) == set(DISCARD_REASONS)


def test_municipio_sin_puntos_escribe_coleccion_vacia_con_procedencia_del_ngbe() -> None:
    document = json.loads(layer_to_geojson_text(_layer()))
    assert document["features"] == []
    assert document["properties"]["procedencia"]["fuente"] == "ign-ngbe"
    assert document["properties"]["procedencia"]["redistribucion"] == "publicable"
    assert len(document["properties"]["procedencias_filtro"]) == 2


def test_es_reproducible_byte_a_byte() -> None:
    assert layer_to_geojson_text(_layer("Fuente A")) == layer_to_geojson_text(_layer("Fuente A"))


def test_sin_licencia_no_se_escribe() -> None:
    layer = _layer("Fuente A", license_="CC BY 4.0")
    bad = MunicipalNamedPlaceLayer(
        municipality=layer.municipality,
        points=layer.points,
        returned=layer.returned,
        number_matched=layer.number_matched,
        discards=layer.discards,
        provenance=ngbe_provenance(None),
        trail_provenances=layer.trail_provenances,
    )
    with pytest.raises(NamedPlaceFileError):
        layer_to_geojson_text(bad)

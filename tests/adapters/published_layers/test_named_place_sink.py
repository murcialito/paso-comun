"""Sink de la capa del NGBE (historia #632). Datos SINTÉTICOS."""

import json
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.published_layers.geojson_sink import GeoJsonPublishedLayerSink
from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.domain.named_place import (
    NAMED_PLACE_ATTRIBUTION,
    NAMED_PLACE_CARD,
    NamedPlacePoint,
    PublishableNamedPlace,
)
from parcel_intel.domain.publication import PublishableLayer
from parcel_intel.domain.published_layers import (
    PUBLISHED_POINT_LAYERS,
    NamedPlaceLayerPublication,
)
from tests.named_place_support import INE, ngbe_provenance


def _publication(count: int = 2) -> NamedPlaceLayerPublication:
    provenance = ngbe_provenance()
    items = tuple(
        PublishableNamedPlace(
            NamedPlacePoint(
                identifier=str(i + 1),
                subtype="pozo",
                class_code="5.5",
                source_tag="MITMA.IGN.BTN25",
                record_date=date(2023, 7, 5),
                point=(469500.0 + i, 4439012.0),
                distance_m=12.0,
            ),
            provenance,
        )
        for i in range(count)
    )
    return NamedPlaceLayerPublication(
        spec=PUBLISHED_POINT_LAYERS["nomenclator_ngbe"],
        municipality_code=INE,
        municipality_name="Colmenar de Oreja",
        content=PublishableLayer[PublishableNamedPlace](
            name="nomenclator_ngbe/28043", items=items, layer_provenance=provenance
        ),
        boundary_provenance=None,
        threshold_m=200.0,
    )


def test_escribe_solo_la_lista_blanca(tmp_path: Path) -> None:
    sink = GeoJsonPublishedLayerSink(tmp_path, "https://example.invalid/repo")
    (published,) = sink.publish([_publication()])
    assert published.path == f"nomenclator_ngbe/{INE}.geojson" and not published.over_threshold
    document = json.loads((tmp_path / published.path).read_text(encoding="utf-8"))
    for feature in document["features"]:
        assert feature["properties"] == {
            "subtipo": "pozo",
            "fecha_dato": "2023-07-05",
            "ficha": NAMED_PLACE_CARD,
        }
    assert document["properties"]["atribucion"] == NAMED_PLACE_ATTRIBUTION
    sidecar = json.loads((tmp_path / (published.path + ".procedencia.json")).read_text("utf-8"))
    assert sidecar["procedencia_limite"] is None
    assert sidecar["transformacion"]["simplificacion"] is None
    assert "poligonos_reparados" not in sidecar["transformacion"]


def test_es_reproducible_byte_a_byte(tmp_path: Path) -> None:
    first, second = tmp_path / "a", tmp_path / "b"
    for directory in (first, second):
        GeoJsonPublishedLayerSink(directory, "u").publish([_publication()])
    for name in (f"nomenclator_ngbe/{INE}.geojson", "indice.json"):
        assert (first / name).read_bytes() == (second / name).read_bytes()


def test_pasar_del_tope_falla_sin_escribir(tmp_path: Path) -> None:
    sink = GeoJsonPublishedLayerSink(tmp_path, "u", size_threshold_bytes=500)
    with pytest.raises(PublishedLayerError, match="pasa de 500 bytes"):
        sink.publish([_publication(count=5)])
    assert not any(tmp_path.iterdir())

"""Lector de las piezas de la capa derivada de vías pecuarias (historia #399). SINTÉTICO."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.trail_layers.geojson_reader import TrailLayerFormatError
from parcel_intel.adapters.trail_layers.livestock_trail_pieces_reader import (
    GeoJsonLivestockTrailPiecesReader,
)
from parcel_intel.domain.published_legal_status import LivestockTrailPiece
from parcel_intel.ports.errors import LivestockTrailLayerOutdatedError, TrailLayerUnavailableError


def _feature(piece_id: str, **properties: object) -> dict[str, object]:
    base: dict[str, object] = {
        "codigo_via": "2818003,1",
        "nombre": "Vereda de las Asperillas. Tramo 1º",
        "tipo": "Vereda",
        "municipio_tramo": "28180",
        "area_m2": 1.0,
    }
    base.update(properties)
    return {
        "type": "Feature",
        "id": piece_id,
        "geometry": {"type": "Polygon", "coordinates": []},
        "properties": {k: v for k, v in base.items() if v is not None},
    }


def _write(directory: Path, *features: dict[str, object], kind: str = "FeatureCollection") -> None:
    directory.mkdir(parents=True, exist_ok=True)
    document = {"type": kind, "features": list(features)}
    (directory / "28043.geojson").write_text(json.dumps(document), encoding="utf-8")


def test_lee_id_y_tramo_de_cada_pieza(tmp_path: Path) -> None:
    _write(
        tmp_path, _feature("VP-1"), _feature("VP-2", codigo_via="2804301", municipio_tramo="28043")
    )
    pieces = GeoJsonLivestockTrailPiecesReader(tmp_path).get_pieces("28043")
    assert pieces == (
        LivestockTrailPiece(
            "VP-1", "2818003,1", "Vereda de las Asperillas. Tramo 1º", "Vereda", "28180"
        ),
        LivestockTrailPiece(
            "VP-2", "2804301", "Vereda de las Asperillas. Tramo 1º", "Vereda", "28043"
        ),
    )


def test_sin_fichero(tmp_path: Path) -> None:
    with pytest.raises(TrailLayerUnavailableError):
        GeoJsonLivestockTrailPiecesReader(tmp_path).get_pieces("28043")


@pytest.mark.parametrize("missing", ["codigo_via", "municipio_tramo"])
def test_capa_anterior_a_399(tmp_path: Path, missing: str) -> None:
    _write(tmp_path, _feature("VP-1"), _feature("VP-2", **{missing: None}))
    with pytest.raises(LivestockTrailLayerOutdatedError):
        GeoJsonLivestockTrailPiecesReader(tmp_path).get_pieces("28043")


@pytest.mark.parametrize(
    "features",
    [
        [_feature("VP-1", municipio_tramo="2818")],
        [_feature("VP-1"), _feature("VP-1")],
        [_feature("VP-1", nombre="")],
        [{"type": "Feature", "properties": {}}],
    ],
)
def test_capa_no_valida(tmp_path: Path, features: list[dict[str, object]]) -> None:
    _write(tmp_path, *features)
    with pytest.raises(TrailLayerFormatError):
        GeoJsonLivestockTrailPiecesReader(tmp_path).get_pieces("28043")


def test_no_es_coleccion_o_no_es_json(tmp_path: Path) -> None:
    _write(tmp_path, _feature("VP-1"), kind="Feature")
    with pytest.raises(TrailLayerFormatError):
        GeoJsonLivestockTrailPiecesReader(tmp_path).get_pieces("28043")
    (tmp_path / "28043.geojson").write_text("{", encoding="utf-8")
    with pytest.raises(TrailLayerFormatError):
        GeoJsonLivestockTrailPiecesReader(tmp_path).get_pieces("28043")


def test_la_clave_de_anchura_de_la_via_entra_en_el_lector_estricto() -> None:
    """#792: `publicar-franja` no debe fallar con la capa regenerada."""
    from parcel_intel.adapters.trail_layers.livestock_trail_pieces_reader import (
        LAYER_PROPERTY_KEYS,
    )

    assert "anchura_media_via_m" in LAYER_PROPERTY_KEYS


def test_lee_una_capa_con_la_anchura_de_la_via(tmp_path: Path) -> None:
    _write(tmp_path, _feature("2818003-1", anchura_media_via_m=19.5))

    pieces = GeoJsonLivestockTrailPiecesReader(tmp_path).get_pieces("28043")

    assert [p.piece_id for p in pieces] == ["2818003-1"]

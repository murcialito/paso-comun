"""Lector de la capa derivada de montes (historia #224). Datos SINTÉTICOS en EPSG:25830."""

import json
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.trail_layers import (
    GeoJsonPublicUtilityForestLayerReader,
    PublicUtilityForestLayerFormatError,
)
from parcel_intel.domain.provenance import Redistribution
from parcel_intel.ports.errors import PublicUtilityForestLayerUnavailableError

X, Y = 455_000.0, 4_436_000.0
SENTINEL = "valor-secreto-rechazado"
PROVENANCE = {
    "fuente": "idem",
    "url": "https://example.invalid/sintetica",
    "fecha_descarga": "2026-11-27",
    "licencia": "CC BY 4.0 Comunidad de Madrid",
    "redistribucion": "publicable",
}


def _ring(dx: float = 0.0) -> list[list[float]]:
    return [[X + dx, Y], [X + dx + 10, Y], [X + dx + 10, Y + 10], [X + dx, Y]]


def _document() -> dict[str, Any]:
    return {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::25830"}},
        "properties": {
            "fuente": "monte_utilidad_publica",
            "municipio": "28157",
            "nombre_municipio": "Valdelaguna",
            "procedencia": PROVENANCE,
            "procedencia_limite": {**PROVENANCE, "redistribucion": "solo_uso_interno"},
            "aviso": "cartografía informativa del catálogo de montes de utilidad pública",
        },
        "features": [
            {
                "type": "Feature",
                "id": "184",
                "geometry": {
                    "type": "MultiPolygon",
                    "coordinates": [[_ring()], [[[x, y, 7.0] for x, y in _ring(50)]]],
                },
                "properties": {
                    "codigo_monte": "184",
                    "nombre": "Monte SINTÉTICO",
                    "area_m2": 100.0,
                    "fecha_dato": None,
                    "procedencia": PROVENANCE,
                },
            },
            {
                "type": "Feature",
                "id": "182-1",
                "geometry": {"type": "Polygon", "coordinates": [_ring(100)]},
                "properties": {
                    "codigo_monte": "182",
                    "nombre": "Otro monte SINTÉTICO",
                    "area_m2": 50.0,
                    "procedencia": {
                        key: value for key, value in PROVENANCE.items() if key != "redistribucion"
                    },
                },
            },
        ],
    }


def _write(tmp_path: Path, document: dict[str, Any] | str) -> GeoJsonPublicUtilityForestLayerReader:
    text = document if isinstance(document, str) else json.dumps(document)
    (tmp_path / "28157.geojson").write_text(text, encoding="utf-8")
    return GeoJsonPublicUtilityForestLayerReader(tmp_path)


def test_lee_piezas_partes_y_procedencias(tmp_path: Path) -> None:
    layer = _write(tmp_path, _document()).get_layer("28157")

    assert layer.municipality_code == "28157"
    assert layer.municipality_name == "Valdelaguna"
    assert layer.provenance.redistribution is Redistribution.PUBLIC
    assert layer.boundary_provenance is not None
    assert layer.boundary_provenance.redistribution is Redistribution.INTERNAL_ONLY
    first, second = layer.pieces
    assert (first.identifier, first.forest_code, first.name) == ("184", "184", "Monte SINTÉTICO")
    assert len(first.geometry.rings) == 2  # multiparte: no se pierde ninguna parte
    assert first.geometry.rings[1][0] == (X + 50, Y)  # la Z se descarta
    assert first.geometry.srid == 25830
    assert second.identifier == "182-1"
    # Sin marca de redistribución: denegar por defecto (ADR 0036).
    assert second.provenance.redistribution is Redistribution.INTERNAL_ONLY


def test_sin_fichero_es_capa_no_disponible(tmp_path: Path) -> None:
    with pytest.raises(PublicUtilityForestLayerUnavailableError) as error:
        GeoJsonPublicUtilityForestLayerReader(tmp_path).get_layer("28157")
    assert error.value.municipality_code == "28157"


def test_codigo_no_valido(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="5 dígitos"):
        GeoJsonPublicUtilityForestLayerReader(tmp_path).get_layer("../x")


def _feature(document: dict[str, Any]) -> dict[str, Any]:
    feature: dict[str, Any] = document["features"][0]
    return feature


def _breaks(case: str, document: dict[str, Any]) -> None:
    feature = _feature(document)
    if case == "otro_crs":
        document["crs"]["properties"]["name"] = "urn:ogc:def:crs:EPSG::4326"
    elif case == "otra_fuente":
        document["properties"]["fuente"] = "via_pecuaria_oficial"
    elif case == "otro_municipio":
        document["properties"]["municipio"] = "28013"
    elif case == "nombre_municipio_vacio":
        document["properties"]["nombre_municipio"] = ""
    elif case == "grados":
        degrees = [[-3.4, 40.1], [-3.3, 40.1], [-3.3, 40.2], [-3.4, 40.1]]
        feature["geometry"]["coordinates"][0][0] = degrees
    elif case == "linea":
        feature["geometry"] = {"type": "LineString", "coordinates": [[X, Y], [X + 1, Y]]}
    elif case == "hueco":
        feature["geometry"]["coordinates"][0].append(_ring())
    elif case == "anillo_corto":
        feature["geometry"]["coordinates"][0][0] = _ring()[:3]
    elif case == "id_que_no_casa":
        feature["id"] = "999"
    elif case == "ids_repetidos":
        document["features"][1]["id"] = "184"
        document["features"][1]["properties"]["codigo_monte"] = "184"
    elif case == "area_negativa":
        feature["properties"]["area_m2"] = -1
    elif case == "sin_procedencia":
        del feature["properties"]["procedencia"]


@pytest.mark.parametrize(
    "case",
    [
        "otro_crs",
        "otra_fuente",
        "otro_municipio",
        "nombre_municipio_vacio",
        "grados",
        "linea",
        "hueco",
        "anillo_corto",
        "id_que_no_casa",
        "ids_repetidos",
        "area_negativa",
        "sin_procedencia",
    ],
)
def test_fichero_que_no_escribio_220_es_error_de_formato(tmp_path: Path, case: str) -> None:
    document = _document()
    _breaks(case, document)
    reader = _write(tmp_path, document)

    with pytest.raises(PublicUtilityForestLayerFormatError) as error:
        reader.get_layer("28157")
    assert error.value.path == tmp_path / "28157.geojson"


def test_json_ilegible(tmp_path: Path) -> None:
    with pytest.raises(PublicUtilityForestLayerFormatError, match="JSON ilegible"):
        _write(tmp_path, "{no es json").get_layer("28157")


@pytest.mark.parametrize("where", ["feature", "coleccion", "raiz", "geometria"])
def test_lista_blanca_estricta_sin_repetir_el_valor(tmp_path: Path, where: str) -> None:
    document = _document()
    holder = {
        "feature": _feature(document)["properties"],
        "coleccion": document["properties"],
        "raiz": document,
        "geometria": _feature(document),
    }[where]
    holder["DS_PROPIETARIO"] = SENTINEL

    with pytest.raises(PublicUtilityForestLayerFormatError) as error:
        _write(tmp_path, document).get_layer("28157")
    assert "DS_PROPIETARIO" in str(error.value)
    assert SENTINEL not in str(error.value)
    assert SENTINEL not in error.value.detail

"""Lector de la capa derivada de planeamiento para publicar (historia #401). SINTÉTICO:
los derivados se escriben con el propio escritor de #398/#494."""

import json
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.trail_layers import GeoJsonPlanningZoneReader, PlanningLayerFormatError
from parcel_intel.domain.planning_polygon import PlanningCategory
from parcel_intel.domain.provenance import Redistribution
from parcel_intel.ports.errors import PlanningLayerUnavailableError
from tests.fixtures.planeamiento_publicacion import (
    CATALOGED_DETAIL,
    ODD_DETAIL,
    write_planning_layers,
)

SENTINEL = "valor-secreto"


@pytest.fixture
def directory(tmp_path: Path) -> Path:
    write_planning_layers(tmp_path)
    return tmp_path


def _edit(path: Path, change: Any) -> None:
    document = json.loads(path.read_text(encoding="utf-8"))
    change(document)
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")


def test_lee_zonas_con_huecos_y_texto_literal(directory: Path) -> None:
    layer = GeoJsonPlanningZoneReader(directory).get_layer("28043")

    assert layer.municipality_name == "Colmenar de Oreja"
    assert layer.provenance.redistribution is Redistribution.PUBLIC
    assert layer.boundary_provenance is not None
    zones = {zone.identifier: zone for zone in layer.zones}
    assert list(zones) == ["900001", "900002", "900003", "900004"]
    assert [len(part.holes) for part in zones["900001"].parts] == [1]
    assert [len(part.holes) for part in zones["900004"].parts] == [1, 0]
    assert zones["900003"].category is PlanningCategory.PARCELACION_CATALOGADA
    assert zones["900003"].official_text == CATALOGED_DETAIL
    assert zones["900004"].official_text == ODD_DETAIL
    assert zones["900001"].official_text == "Suelo No Urbanizable Común"
    assert zones["900002"].instrument == "PLAN GENERAL SINTÉTICO"


def test_capa_vacia_da_cero_zonas(directory: Path) -> None:
    layer = GeoJsonPlanningZoneReader(directory).get_layer("28052")
    assert layer.zones == ()
    # La procedencia de una capa vacía es la del límite del IGN: interna.
    assert layer.provenance.redistribution is Redistribution.INTERNAL_ONLY


def test_sin_fichero_es_no_disponible(tmp_path: Path) -> None:
    with pytest.raises(PlanningLayerUnavailableError):
        GeoJsonPlanningZoneReader(tmp_path).get_layer("28043")


def test_codigo_no_valido(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="5 dígitos"):
        GeoJsonPlanningZoneReader(tmp_path).get_layer("280")


@pytest.mark.parametrize(
    ("license_text", "mark", "expected"),
    [
        ("CC BY 4.0 Comunidad de Madrid", "publicable", Redistribution.PUBLIC),
        ("CC BY 4.0 Comunidad de Madrid", "solo_uso_interno", Redistribution.INTERNAL_ONLY),
        ("CC BY 4.0", "publicable", Redistribution.INTERNAL_ONLY),
    ],
)
def test_doble_comprobacion_de_licencia(
    directory: Path, license_text: str, mark: str, expected: Redistribution
) -> None:
    path = directory / "28043.geojson"

    def change(document: dict[str, Any]) -> None:
        holders = [document["properties"]] + [f["properties"] for f in document["features"]]
        for holder in holders:
            holder["procedencia"]["licencia"] = license_text
            holder["procedencia"]["redistribucion"] = mark

    _edit(path, change)
    layer = GeoJsonPlanningZoneReader(directory).get_layer("28043")
    assert layer.provenance.redistribution is expected
    assert {zone.provenance.redistribution for zone in layer.zones} == {expected}


def _feature(index: int, key: str, value: object) -> Any:
    def change(document: dict[str, Any]) -> None:
        document["features"][index]["properties"][key] = value

    return change


@pytest.mark.parametrize(
    ("change", "fragment"),
    [
        (lambda d: d["properties"].pop("formato"), "capa anterior a #494"),
        (lambda d: d["properties"].update(formato="planeamiento@1"), "capa anterior a #494"),
        (lambda d: d["properties"].update(aviso="otro"), "aviso distinto"),
        (lambda d: d["properties"].update(fuente="otra"), "fuente"),
        (lambda d: d["properties"].update(municipio="28013"), "municipio"),
        (lambda d: d["crs"]["properties"].update(name="EPSG:4326"), "CRS"),
        (_feature(0, "NM_AREA", SENTINEL), "features.0.properties.NM_AREA"),
        (lambda d: d["properties"].update(DS_PROPIETARIO=SENTINEL), "DS_PROPIETARIO"),
        (_feature(0, "categoria", "urbano"), "categoria: no corresponde"),
        (_feature(0, "clasificacion_general", SENTINEL), "fuera de la tabla"),
        (_feature(0, "instrumento", None), "sin su instrumento"),
        (_feature(0, "instrumento", ""), "sin su instrumento"),
        (_feature(0, "fecha_aprobacion", None), "sin su instrumento"),
        (_feature(0, "fecha_aprobacion", SENTINEL), "fecha_aprobacion"),
        (lambda d: d["features"][1].update(id=d["features"][0]["id"]), "id repetido"),
        (
            lambda d: d["features"][0]["properties"]["procedencia"].update(url="otra"),
            "distinta de la de la colección",
        ),
        (
            lambda d: d["features"][0]["geometry"]["coordinates"][0].pop(),
            "anillo sin cerrar",
        ),
        (
            lambda d: d["features"][0]["geometry"].update(coordinates=[[[-3.5, 40.1]] * 4]),
            "fuera del rango",
        ),
    ],
)
def test_fichero_no_valido_sin_repetir_valores(directory: Path, change: Any, fragment: str) -> None:
    path = directory / "28043.geojson"
    _edit(path, change)
    with pytest.raises(PlanningLayerFormatError) as error:
        GeoJsonPlanningZoneReader(directory).get_layer("28043")
    assert fragment in error.value.detail
    assert SENTINEL not in str(error.value)
    assert error.value.path == path


def test_json_ilegible(directory: Path) -> None:
    (directory / "28043.geojson").write_text("{no", encoding="utf-8")
    with pytest.raises(PlanningLayerFormatError, match="JSON ilegible"):
        GeoJsonPlanningZoneReader(directory).get_layer("28043")

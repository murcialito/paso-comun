"""Tests de `GeoJsonPlanningLayerReader` (historia #415): inverso estricto del escritor de #398."""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.road_layer_files.planning_reader import GeoJsonPlanningLayerReader
from parcel_intel.domain.planning_polygon import PlanningCategory
from parcel_intel.ports.errors import PlanningLayerInvalidError, PlanningLayerUnavailableError
from tests.fixtures.planeamiento_trozos import escenario as esc


def _write(tmp_path: Path) -> Path:
    return esc.write_layer(tmp_path)


def _edit(path: Path, change: Any) -> None:
    data = json.loads(path.read_text("utf-8"))
    change(data)
    path.write_text(json.dumps(data), "utf-8")


def test_lee_lo_que_escribe_el_escritor(tmp_path: Path) -> None:
    path = _write(tmp_path)
    snapshot = GeoJsonPlanningLayerReader(tmp_path).read(esc.INE)
    assert snapshot.municipality_code == esc.INE
    assert snapshot.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()
    assert snapshot.provenance == esc.IDEM
    by_id = {p.record_id: p for p in snapshot.polygons}
    assert set(by_id) == {record_id for record_id, *_ in esc.POLYGONS}
    assert by_id["par-cat"].category is PlanningCategory.PARCELACION_CATALOGADA
    assert by_id["ur-noprog"].detailed_classification == ""
    assert by_id["ur-contra"].detailed_classification == "No Programado"
    assert len(by_id["nu-grande"].geometry.rings) == 1


def test_sin_fichero_es_ausente(tmp_path: Path) -> None:
    with pytest.raises(PlanningLayerUnavailableError):
        GeoJsonPlanningLayerReader(tmp_path).read(esc.INE)


def test_codigo_no_valido(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        GeoJsonPlanningLayerReader(tmp_path).read("2804")


@pytest.mark.parametrize(
    ("change", "fragment"),
    [
        (lambda d: d["properties"].update(fuente="montes"), "fuente"),
        (lambda d: d["crs"]["properties"].update(name="urn:ogc:def:crs:EPSG::4326"), "CRS"),
        (lambda d: d["properties"].pop("procedencia"), "procedencia"),
        (lambda d: d["properties"].update(extra=1), "extra"),
        (lambda d: d["features"][2]["properties"].pop("instrumento"), "instrumento"),
        (lambda d: d["features"][0]["properties"].update(fecha_bocm="ayer"), "fecha_bocm"),
        (lambda d: d["features"][0]["properties"].update(categoria="otra"), "categoria"),
        (
            lambda d: d["features"][0]["properties"].update(clasificacion_general="Zona Rara"),
            "fuera de la tabla",
        ),
        (
            lambda d: d["features"][0].update(
                geometry={"type": "LineString", "coordinates": [[0, 0], [1, 1]]}
            ),
            "geometry",
        ),
        (
            lambda d: d["features"][0]["geometry"].update(
                coordinates=[[[1.0, 2.0], [1.0, 3.0], [2.0, 3.0], [1.0, 2.0]]]
            ),
            "EPSG:25830",
        ),
    ],
)
def test_ficheros_no_validos(tmp_path: Path, change: Any, fragment: str) -> None:
    path = _write(tmp_path)
    _edit(path, change)
    with pytest.raises(PlanningLayerInvalidError) as raised:
        GeoJsonPlanningLayerReader(tmp_path).read(esc.INE)
    message = str(raised.value)
    assert message.startswith("capa de planeamiento: ")
    assert fragment in message
    assert "Zona Rara" not in message
    assert raised.value.municipality_code == esc.INE


def test_detalle_vacio_se_lee_como_cadena_vacia_y_multipoligono(tmp_path: Path) -> None:
    path = _write(tmp_path)

    def to_multi(data: dict[str, Any]) -> None:
        geometry = data["features"][0]["geometry"]
        ring = geometry["coordinates"][0]
        shifted = [[x + 5000, y] for x, y in ring]
        data["features"][0]["geometry"] = {
            "type": "MultiPolygon",
            "coordinates": [[ring], [shifted]],
        }

    _edit(path, to_multi)
    snapshot = GeoJsonPlanningLayerReader(tmp_path).read(esc.INE)
    first_id = json.loads(path.read_text("utf-8"))["features"][0]["id"]
    [polygon] = [p for p in snapshot.polygons if p.record_id == first_id]
    assert len(polygon.geometry.rings) == 2


@pytest.mark.parametrize("anterior", ["quitar", "planeamiento@1"])
def test_capa_anterior_a_494_da_la_pista_de_regenerar(tmp_path: Path, anterior: str) -> None:
    path = _write(tmp_path)

    def change(data: dict[str, Any]) -> None:
        if anterior == "quitar":
            data["properties"].pop("formato")
        else:
            data["properties"]["formato"] = anterior

    _edit(path, change)
    with pytest.raises(PlanningLayerInvalidError, match="planeamiento-municipios --sin-red"):
        GeoJsonPlanningLayerReader(tmp_path).read(esc.INE)

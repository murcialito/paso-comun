"""Lector estricto de la capa publicada de servidumbre de cauces (historia #1009, ADR 0169)."""

import copy
import hashlib
from pathlib import Path

import pytest

from parcel_intel.adapters.published_layers.projection import PyprojMetricProjection
from parcel_intel.adapters.published_layers.watercourse_zones import (
    FORMAT_REASON,
    GEOMETRY_REASON,
    HOLES_REASON,
    ID_GAP_REASON,
    NOT_REDISTRIBUTABLE_REASON,
    OTHER_MUNICIPALITY_REASON,
    PublishedWatercourseZoneReader,
)
from parcel_intel.ports.errors import WatercourseZonesInvalidError
from tests.fixtures.backoffice_indicios.generar import INE
from tests.watercourse_crossing_support import (
    FULL_A,
    layer_document,
    layer_feature,
    rect,
    write_layer,
)


def _read(root: Path) -> object:
    return PublishedWatercourseZoneReader(root, PyprojMetricProjection()).read(INE)


def _fails(root: Path, document: dict[str, object], reason: str) -> None:
    write_layer(root, document)
    with pytest.raises(WatercourseZonesInvalidError) as error:
        _read(root)
    assert error.value.reason == reason
    assert str(root) not in str(error.value)


def test_lee_proyecta_y_agrupa_por_nombre(tmp_path: Path) -> None:
    path = write_layer(
        tmp_path,
        layer_document(
            [
                layer_feature(1, FULL_A, "Río B"),
                layer_feature(2, rect(-3.39, 40.1, -3.388, 40.101), None),
                layer_feature(3, rect(-3.37, 40.1, -3.368, 40.101), "Arroyo A"),
                layer_feature(4, rect(-3.36, 40.1, -3.358, 40.101), "Río B"),
            ]
        ),
    )
    zones = _read(tmp_path)
    assert zones is not None
    assert [z.name for z in zones.zones] == ["Arroyo A", "Río B", None]  # type: ignore[attr-defined]
    assert [len(z.parts) for z in zones.zones] == [1, 2, 1]  # type: ignore[attr-defined]
    x, y = zones.zones[0].parts[0].exterior[0]  # type: ignore[attr-defined]
    assert 400_000 < x < 600_000 and 4_400_000 < y < 4_500_000  # EPSG:25830
    assert zones.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()  # type: ignore[attr-defined]
    assert zones.source == "idee-watercourse"  # type: ignore[attr-defined]


def test_acepta_multipoligonos(tmp_path: Path) -> None:
    geometry = {
        "type": "MultiPolygon",
        "coordinates": [[FULL_A], [rect(-3.39, 40.1, -3.388, 40.101)]],
    }
    write_layer(tmp_path, layer_document([layer_feature(1, None, "Río", geometry=geometry)]))
    zones = _read(tmp_path)
    assert zones is not None and len(zones.zones[0].parts) == 2  # type: ignore[attr-defined]


def test_sin_fichero_es_none(tmp_path: Path) -> None:
    assert _read(tmp_path) is None


def test_otro_municipio(tmp_path: Path) -> None:
    document = layer_document([layer_feature(1, FULL_A, "Río")])
    document["properties"]["municipio"] = "28001"  # type: ignore[index]
    _fails(tmp_path, document, OTHER_MUNICIPALITY_REASON)


def test_no_redistribuible(tmp_path: Path) -> None:
    document = layer_document([layer_feature(1, FULL_A, "Río")], redistribucion="solo_uso_interno")
    _fails(tmp_path, document, NOT_REDISTRIBUTABLE_REASON)


def test_otra_clave_en_la_coleccion_o_en_la_feature(tmp_path: Path) -> None:
    base = layer_document([layer_feature(1, FULL_A, "Río")])
    extra = copy.deepcopy(base)
    extra["properties"]["propietario"] = "x"  # type: ignore[index]
    _fails(tmp_path, extra, FORMAT_REASON)
    extra = copy.deepcopy(base)
    extra["features"][0]["properties"]["ref_catastral"] = "x"  # type: ignore[index]
    _fails(tmp_path, extra, FORMAT_REASON)
    other_layer = copy.deepcopy(base)
    other_layer["properties"]["capa"] = "otra"  # type: ignore[index]
    _fails(tmp_path, other_layer, FORMAT_REASON)


def test_ids_con_hueco_o_de_otro_municipio(tmp_path: Path) -> None:
    gap = layer_document([layer_feature(1, FULL_A, "A"), layer_feature(3, FULL_A, "B")])
    _fails(tmp_path, gap, ID_GAP_REASON)
    foreign = layer_document([layer_feature(1, FULL_A, "A", ine="28001")])
    _fails(tmp_path, foreign, ID_GAP_REASON)


def test_poligono_con_huecos(tmp_path: Path) -> None:
    hole = rect(-3.3805, 40.1, -3.3795, 40.1005)
    geometry = {"type": "Polygon", "coordinates": [FULL_A, hole]}
    _fails(
        tmp_path, layer_document([layer_feature(1, None, "Río", geometry=geometry)]), HOLES_REASON
    )


def test_geometria_que_no_vale(tmp_path: Path) -> None:
    open_ring = {"type": "Polygon", "coordinates": [FULL_A[:-1]]}
    _fails(
        tmp_path, layer_document([layer_feature(1, None, "R", geometry=open_ring)]), GEOMETRY_REASON
    )
    nan = [[float("nan"), 40.1]] * 4
    _fails(
        tmp_path,
        layer_document(
            [layer_feature(1, None, "R", geometry={"type": "Polygon", "coordinates": [nan]})]
        ),
        GEOMETRY_REASON,
    )
    empty = {"type": "MultiPolygon", "coordinates": []}
    _fails(tmp_path, layer_document([layer_feature(1, None, "R", geometry=empty)]), GEOMETRY_REASON)


def test_nombre_vacio_o_demasiado_largo(tmp_path: Path) -> None:
    _fails(tmp_path, layer_document([layer_feature(1, FULL_A, "  ")]), FORMAT_REASON)
    _fails(tmp_path, layer_document([layer_feature(1, FULL_A, "x" * 121)]), FORMAT_REASON)


def test_json_roto(tmp_path: Path) -> None:
    write_layer(tmp_path, {})
    (tmp_path / "servidumbre_cauces" / f"{INE}.geojson").write_text("{no", encoding="utf-8")
    with pytest.raises(WatercourseZonesInvalidError) as error:
        _read(tmp_path)
    assert error.value.reason == FORMAT_REASON

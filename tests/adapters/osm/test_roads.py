import json
from pathlib import Path

import pytest

from parcel_intel.adapters.osm.parsing import (
    OverpassResponseError,
    parse_roads,
    validate_roads_response,
)
from parcel_intel.adapters.osm.query import build_query, build_road_query
from parcel_intel.domain.osm_road import OSM_ROAD_CLASSES

FIXTURES = Path(__file__).parents[2] / "fixtures" / "osm_viales"
BBOX = (449341.0, 4431623.0, 470701.0, 4442905.0)


def test_las_fixtures_validan_no_traen_etiquetas_y_se_leen_en_25830() -> None:
    for road_class in OSM_ROAD_CLASSES:
        body = (FIXTURES / f"respuesta_{road_class}.json").read_bytes()
        assert validate_roads_response(body) == "2026-12-25T10:00:00Z"
        assert "tags" not in json.loads(body)["elements"][0]
        roads = parse_roads(body, road_class)
        assert roads and all(r.road_class == road_class for r in roads)
        assert all(
            400_000 < x < 600_000 and 4_000_000 < y < 5_000_000 for r in roads for x, y in r.points
        )


def test_un_nodo_o_etiquetas_invalidan_una_respuesta_de_viales() -> None:
    node = (
        b'{"osm3s": {"timestamp_osm_base": "t"}, "elements": '
        b'[{"type": "node", "id": 1, "lat": 1.0, "lon": 2.0}]}'
    )
    with pytest.raises(OverpassResponseError):
        validate_roads_response(node)
    with pytest.raises(OverpassResponseError):
        parse_roads(node, "track")


def test_la_consulta_de_viales_no_toca_la_de_barreras() -> None:
    assert build_query(BBOX, "gate").startswith("[out:json][timeout:120]")
    assert build_road_query(BBOX, "track").startswith("[out:json][timeout:180]")
    assert "node" not in build_road_query(BBOX, "track")
    assert "tertiary_link" in build_road_query(BBOX, "tertiary")
    assert "unclassified_link" not in build_road_query(BBOX, "unclassified")
    assert build_road_query(BBOX, "service").endswith('(way["highway"="service"];);out skel geom;')

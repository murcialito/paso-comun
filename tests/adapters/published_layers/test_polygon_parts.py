"""Polígonos con huecos publicados válidos y su simplificación (historia #401, ADR 0118).
Datos SINTÉTICOS en EPSG:25830."""

from datetime import date
from typing import Any

import pytest
from shapely.geometry import shape

from parcel_intel.adapters.published_layers import PublishedLayerError
from parcel_intel.adapters.published_layers.polygons import valid_polygon_parts_geojson
from parcel_intel.adapters.published_layers.projection import to_lonlat
from parcel_intel.adapters.published_layers.simplification import simplify_polygon_parts
from parcel_intel.domain.geometry import PolygonPart
from parcel_intel.domain.planning_polygon import PlanningCategory
from parcel_intel.domain.planning_zone import PlanningZone
from parcel_intel.domain.provenance import Provenance

X, Y = 455_000.0, 4_436_000.0
LABEL = "planeamiento/28043 feature '900'"


def _rect(x: float, y: float, w: float, h: float) -> tuple[tuple[float, float], ...]:
    return ((x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y))


HOLED = PolygonPart(_rect(X, Y, 500, 500), (_rect(X + 100, Y + 100, 100, 100),))
SLIVER = (
    (X + 1000, Y),
    (X + 1100, Y),
    (X + 1100, Y + 10),
    (X + 1000, Y + 10),
    (X + 1000, Y + 0.02),
    (X + 1099, Y + 0.01),
    (X + 1000, Y),
)
SPECK = ((X, Y), (X + 0.01, Y), (X + 0.01, Y + 0.01), (X, Y))


def _polygons(geometry: dict[str, Any]) -> list[Any]:
    coordinates: Any = geometry["coordinates"]
    return [coordinates] if geometry["type"] == "Polygon" else coordinates


def test_una_parte_con_hueco_es_polygon_con_dos_anillos() -> None:
    geometry, repaired = valid_polygon_parts_geojson((HOLED,), LABEL)

    assert not repaired
    assert geometry["type"] == "Polygon"
    coordinates: Any = geometry["coordinates"]
    assert coordinates == [to_lonlat(HOLED.exterior), to_lonlat(HOLED.holes[0])]
    assert shape(geometry).is_valid


def test_varias_partes_es_multipolygon() -> None:
    geometry, repaired = valid_polygon_parts_geojson(
        (HOLED, PolygonPart(_rect(X + 2000, Y, 50, 50))), LABEL
    )
    assert not repaired
    assert geometry["type"] == "MultiPolygon"
    assert [len(polygon) for polygon in _polygons(geometry)] == [2, 1]


def test_repara_la_astilla_conservando_el_hueco_de_forma_determinista() -> None:
    parts = (HOLED, PolygonPart(SLIVER))
    first, repaired = valid_polygon_parts_geojson(parts, LABEL)
    second, _ = valid_polygon_parts_geojson(parts, LABEL)

    assert repaired and first == second
    assert shape(first).is_valid
    assert sorted(len(polygon) - 1 for polygon in _polygons(first)) == [0, 1]


def test_irreparable_o_vacio_falla_con_la_etiqueta() -> None:
    with pytest.raises(PublishedLayerError, match="feature '900'"):
        valid_polygon_parts_geojson((PolygonPart(SPECK),), LABEL)
    with pytest.raises(PublishedLayerError, match="sin geometría"):
        valid_polygon_parts_geojson((), LABEL)


def _circle_ring(cx: float, cy: float, radius: float, n: int) -> tuple[tuple[float, float], ...]:
    import math

    points = [
        (cx + radius * math.cos(2 * math.pi * k / n), cy + radius * math.sin(2 * math.pi * k / n))
        for k in range(n)
    ]
    return (*points, points[0])


def test_simplificacion_conserva_partes_y_huecos() -> None:
    dense = PolygonPart(_circle_ring(X, Y, 400, 2000), (_circle_ring(X, Y, 100, 1000),))
    zone = PlanningZone(
        identifier="1",
        category=PlanningCategory.NO_URBANIZABLE,
        official_text="Suelo No Urbanizable Común",
        instrument="NORMAS",
        instrument_date=date(1985, 1, 30),
        parts=(dense, PolygonPart(_circle_ring(X + 2000, Y, 300, 1500))),
        provenance=Provenance("idem", "u", date(2026, 12, 6), "CC BY 4.0 Comunidad de Madrid"),
    )
    (simplified,) = simplify_polygon_parts((zone,), 2.0)

    assert len(simplified.parts) == 2
    assert len(simplified.parts[0].holes) == 1
    assert len(simplified.parts[0].exterior) < len(dense.exterior)
    assert len(simplified.parts[0].holes[0]) < len(dense.holes[0])
    geometry, _ = valid_polygon_parts_geojson(simplified.parts, LABEL)
    assert shape(geometry).is_valid

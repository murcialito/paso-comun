"""Tests de `ShapelyLineAreaLength` (historia #403, ADR 0124)."""

import pytest

from parcel_intel.adapters.shapely_geometry import ShapelyLineAreaLength
from parcel_intel.domain.geometry import MultiLineGeometry, PolygonPart

X0, Y0 = 465000.0, 4440000.0


def _square(x: float, y: float, side: float) -> tuple[tuple[float, float], ...]:
    x, y = X0 + x, Y0 + y
    return ((x, y), (x + side, y), (x + side, y + side), (x, y + side), (x, y))


def _line(*points: tuple[float, float], srid: int = 25830) -> MultiLineGeometry:
    return MultiLineGeometry((tuple((X0 + x, Y0 + y) for x, y in points),), srid)


def test_hueco_multiparte_union_y_sin_cruce() -> None:
    holed = (PolygonPart(_square(0, 0, 200), (_square(60, 10, 80),)),)
    multi = (PolygonPart(_square(300, 0, 100)), PolygonPart(_square(500, 0, 100)))
    touching = (PolygonPart(_square(200, 0, 100)),)
    lines = [
        _line((-50, 50), (650, 50)),
        _line((1000, 1000), (1100, 1000)),
        _line((200, 10), (200, 70)),  # por la frontera común de `holed` y `touching`
    ]
    found = ShapelyLineAreaLength().lengths_inside(lines, [holed, multi, touching], 25830)
    across, outside, border = found
    assert across.per_zone == pytest.approx((120.0, 200.0, 100.0))
    assert across.union == pytest.approx(420.0)
    assert outside.per_zone == (0.0, 0.0, 0.0) and outside.union == 0.0
    assert border.per_zone == pytest.approx((60.0, 0.0, 60.0))
    assert border.union == pytest.approx(60.0)


def test_sin_zonas_lineas_degeneradas_y_srid() -> None:
    adapter = ShapelyLineAreaLength()
    (empty,) = adapter.lengths_inside([_line((0, 0), (10, 0))], [], 25830)
    assert empty.per_zone == () and empty.union == 0.0
    degenerate = MultiLineGeometry((((X0, Y0),), ((X0, Y0), (X0, Y0))), 25830)
    (zero,) = adapter.lengths_inside([degenerate], [(PolygonPart(_square(-5, -5, 10)),)], 25830)
    assert zero.union == 0.0 and zero.per_zone == (0.0,)
    with pytest.raises(ValueError):
        adapter.lengths_inside([], [], 4326)
    with pytest.raises(ValueError):
        adapter.lengths_inside([_line((0, 0), (1, 0), srid=4326)], [], 25830)

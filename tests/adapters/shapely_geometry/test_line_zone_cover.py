"""Tests de `ShapelyLineZoneCover` (historia #415)."""

import pytest

from parcel_intel.adapters.shapely_geometry.line_zone_cover import ShapelyLineZoneCover
from parcel_intel.domain.geometry import Geometry

X, Y = 450000.0, 4435000.0


def rect(x0: float, y0: float, x1: float, y1: float, srid: int = 25830) -> Geometry:
    a, b, c, d = X + x0, Y + y0, X + x1, Y + y1
    return Geometry((((a, b), (c, b), (c, d), (a, d), (a, b)),), srid)


def line(*points: tuple[float, float]) -> tuple[tuple[float, float], ...]:
    return tuple((X + x, Y + y) for x, y in points)


def test_lo_solapado_cuenta_para_la_primera_zona() -> None:
    inner = rect(40, -10, 60, 10)
    outer = rect(0, -10, 100, 10)
    [row] = ShapelyLineZoneCover().lengths_inside([line((-10, 0), (110, 0))], [inner, outer])
    assert row == pytest.approx((20.0, 80.0))


def test_borde_compartido_no_cuenta_dos_veces() -> None:
    left = rect(0, 0, 50, 10)
    right = rect(50, 0, 100, 10)
    along, across = ShapelyLineZoneCover().lengths_inside(
        [line((50, 0), (50, 10)), line((0, 5), (100, 5))], [left, right]
    )
    assert along == pytest.approx((10.0, 0.0))  # sobre el borde común: una sola vez
    assert across == pytest.approx((50.0, 50.0))


def test_zona_multiparte_y_linea_que_sale_y_vuelve() -> None:
    zone = Geometry(rect(0, 0, 10, 10).rings + rect(20, 0, 30, 10).rings, 25830)
    [row] = ShapelyLineZoneCover().lengths_inside([line((-5, 5), (35, 5))], [zone])
    assert row == pytest.approx((20.0,))


def test_linea_degenerada_y_sin_zonas() -> None:
    cover = ShapelyLineZoneCover()
    assert cover.lengths_inside([line((0, 0))], [rect(0, 0, 1, 1)]) == ((0.0,),)
    assert cover.lengths_inside([line((0, 0), (0, 0))], [rect(-1, -1, 1, 1)]) == ((0.0,),)
    assert cover.lengths_inside([line((0, 0), (5, 0))], []) == ((),)
    assert cover.lengths_inside([], [rect(0, 0, 1, 1)]) == ()


def test_zona_lejos_y_contacto_puntual() -> None:
    far = rect(1000, 1000, 1010, 1010)
    touch = rect(10, 0, 20, 10)  # la línea solo toca su esquina
    rows = ShapelyLineZoneCover().lengths_inside([line((0, -10), (10, 0))], [far, touch])
    assert rows == ((0.0, 0.0),)


def test_zona_invalida_se_repara() -> None:
    bowtie = Geometry((((X, Y), (X + 10, Y + 10), (X + 10, Y), (X, Y + 10), (X, Y)),), 25830)
    [row] = ShapelyLineZoneCover().lengths_inside([line((0, 2), (10, 2))], [bowtie])
    assert row[0] == pytest.approx(4.0)


def test_srid_distinto_falla() -> None:
    with pytest.raises(ValueError):
        ShapelyLineZoneCover().lengths_inside([line((0, 0), (1, 0))], [rect(0, 0, 1, 1, 4326)])

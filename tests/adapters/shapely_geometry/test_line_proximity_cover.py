"""Metros a <= d de cada línea objetivo y de su unión (historia #625)."""

import pytest

from parcel_intel.adapters.shapely_geometry.line_proximity_cover import ShapelyLineProximityCover
from parcel_intel.domain.geometry import MultiLineGeometry

COVER = ShapelyLineProximityCover()
STRETCH = ((0.0, 0.0), (200.0, 0.0))


def _target(*points: tuple[float, float]) -> MultiLineGeometry:
    return MultiLineGeometry((points,), 25830)


def test_por_objetivo_y_union_sin_contar_dos_veces() -> None:
    a = _target((0.0, 5.0), (100.0, 5.0))
    b = _target((50.0, -5.0), (150.0, -5.0))
    result = COVER.lengths_near([STRETCH], [a, b], 10.0)
    assert result.per_target[0] == pytest.approx(108.66, abs=0.2)
    assert result.per_target[1] == pytest.approx(117.32, abs=0.2)
    assert result.any_target == pytest.approx(158.66, abs=0.2)


def test_sin_objetivos_y_errores() -> None:
    result = COVER.lengths_near([STRETCH], [], 10.0)
    assert result.per_target == () and result.any_target == 0.0
    with pytest.raises(ValueError):
        COVER.lengths_near([STRETCH], [MultiLineGeometry((STRETCH,), 4326)], 10.0)
    with pytest.raises(ValueError):
        COVER.lengths_near([STRETCH], [_target((0.0, 0.0), (1.0, 0.0))], 0.0)


def test_lineas_degeneradas_no_suman() -> None:
    target = _target((0.0, 0.0), (200.0, 0.0))
    result = COVER.lengths_near([((0.0, 0.0),), ((5.0, 5.0), (5.0, 5.0))], [target], 10.0)
    assert result.per_target == (0.0,) and result.any_target == 0.0
    empty = COVER.lengths_near([STRETCH], [MultiLineGeometry((((1.0, 1.0),),), 25830)], 10.0)
    assert empty.per_target == (0.0,) and empty.any_target == 0.0


def test_anillo_conserva_el_hueco() -> None:
    ring = _target(
        (-150.0, -150.0), (150.0, -150.0), (150.0, 150.0), (-150.0, 150.0), (-150.0, -150.0)
    )
    inside = ((-100.0, 0.0), (100.0, 0.0))
    assert COVER.lengths_near([inside], [ring], 10.0).any_target == 0.0
    near = ((-145.0, 0.0), (-100.0, 0.0))
    assert COVER.lengths_near([near], [ring], 10.0).any_target == pytest.approx(5.0, abs=0.01)

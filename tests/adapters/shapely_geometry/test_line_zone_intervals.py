"""Tests de `ShapelyLineZoneIntervals` (historia #706)."""

import pytest

from parcel_intel.adapters.shapely_geometry.line_zone_cover import (
    ShapelyLineZoneCover,
    ShapelyLineZoneIntervals,
)
from tests.adapters.shapely_geometry.test_line_zone_cover import line, rect


def _flat(intervals: tuple[tuple[float, float], ...]) -> list[float]:
    return [value for interval in intervals for value in interval]


def test_intervalos_a_lo_largo_de_la_linea() -> None:
    zone = rect(30, -10, 60, 10)
    [found] = ShapelyLineZoneIntervals().intervals_inside(
        [line((0, 0), (100, 0))], [zone], frozenset({0})
    )
    assert _flat(found) == pytest.approx([30.0, 60.0])


def test_sin_seleccion_y_linea_degenerada() -> None:
    zone = rect(30, -10, 60, 10)
    intervals = ShapelyLineZoneIntervals()
    assert intervals.intervals_inside([line((0, 0), (100, 0))], [zone], frozenset()) == ((),)
    assert intervals.intervals_inside([line((0, 0))], [zone], frozenset({0})) == ((),)


def test_lo_solapado_por_una_zona_anterior_no_cuenta() -> None:
    """Mismo reparto que `ShapelyLineZoneCover`: la zona anterior (menor) se queda lo suyo."""
    urban = rect(40, -10, 50, 10)
    infra = rect(30, -10, 60, 10)
    lines = [line((0, 0), (100, 0))]
    [found] = ShapelyLineZoneIntervals().intervals_inside(lines, [urban, infra], frozenset({1}))
    assert _flat(found) == pytest.approx(_flat(((30.0, 40.0), (50.0, 60.0))))
    [row] = ShapelyLineZoneCover().lengths_inside(lines, [urban, infra])
    assert sum(b - a for a, b in found) == pytest.approx(row[1])


def test_segmentos_en_orden_y_anillo() -> None:
    """Por segmento: un anillo que entra y sale cerca de su arranque da dos intervalos."""
    zone = rect(-10, -10, 10, 10)
    ring = line((0, 0), (100, 0), (100, 100), (0, 100), (0, 0))
    [found] = ShapelyLineZoneIntervals().intervals_inside([ring], [zone], frozenset({0}))
    assert _flat(found) == pytest.approx(_flat(((0.0, 10.0), (390.0, 400.0))))


def test_vertice_dentro_funde_los_dos_segmentos() -> None:
    zone = rect(40, -10, 60, 10)
    [found] = ShapelyLineZoneIntervals().intervals_inside(
        [line((0, 0), (50, 0), (100, 0))], [zone], frozenset({0})
    )
    assert _flat(found) == pytest.approx([40.0, 60.0])

"""Resta de pasillos con `shapely` (historia #772, ADR 0136)."""

import pytest

from parcel_intel.adapters.shapely_geometry import ShapelyCorridorSubtractor
from parcel_intel.domain.geometry import Geometry, polygon_part_area

SURFACE = Geometry(
    rings=(((0.0, 0.0), (1000.0, 0.0), (1000.0, 75.0), (0.0, 75.0), (0.0, 0.0)),), srid=25830
)


def _box(part: object) -> tuple[float, float, float, float]:
    exterior = part.exterior  # type: ignore[attr-defined]
    xs = [x for x, _ in exterior]
    ys = [y for _, y in exterior]
    return min(xs), min(ys), max(xs), max(ys)


def test_trozo_central_deja_dos_partes_ordenadas() -> None:
    line = ((400.0, 37.5), (600.0, 37.5))
    parts = ShapelyCorridorSubtractor().subtract_corridors(SURFACE, (line,), 40.0)
    assert [_box(p) for p in parts] == [(0.0, 0.0, 400.0, 75.0), (600.0, 0.0, 1000.0, 75.0)]
    assert [round(polygon_part_area(p)) for p in parts] == [30000, 30000]


def test_los_extremos_son_planos() -> None:
    line = ((400.0, 37.5), (600.0, 37.5))
    [left, right] = ShapelyCorridorSubtractor().subtract_corridors(SURFACE, (line,), 40.0)
    assert _box(left)[2] == 400.0 and _box(right)[0] == 600.0  # sin casquete redondo


def test_pasillo_interior_deja_una_parte_con_hueco() -> None:
    wide = Geometry(
        rings=(((0.0, 0.0), (1000.0, 0.0), (1000.0, 300.0), (0.0, 300.0), (0.0, 0.0)),), srid=25830
    )
    line = ((400.0, 150.0), (600.0, 150.0))
    [part] = ShapelyCorridorSubtractor().subtract_corridors(wide, (line,), 40.0)
    assert len(part.holes) == 1


def test_sin_solape_devuelve_los_anillos_tal_cual() -> None:
    line = ((400.0, 500.0), (600.0, 500.0))
    parts = ShapelyCorridorSubtractor().subtract_corridors(SURFACE, (line,), 40.0)
    assert tuple(p.exterior for p in parts) == SURFACE.rings and not any(p.holes for p in parts)


def test_pasillo_que_cubre_todo_da_vacio_y_semiancho_no_positivo_falla() -> None:
    line = ((-10.0, 37.5), (1010.0, 37.5))
    assert ShapelyCorridorSubtractor().subtract_corridors(SURFACE, (line,), 40.0) == ()
    with pytest.raises(ValueError):
        ShapelyCorridorSubtractor().subtract_corridors(SURFACE, (line,), 0.0)

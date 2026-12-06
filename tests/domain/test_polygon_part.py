import pytest

from parcel_intel.domain.geometry import PolygonPart, polygon_part_area

SQUARE = ((0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0), (0.0, 0.0))
HOLE = ((10.0, 10.0), (10.0, 20.0), (20.0, 20.0), (20.0, 10.0), (10.0, 10.0))


def test_area_resta_los_huecos_sin_importar_la_orientacion() -> None:
    assert polygon_part_area(PolygonPart(SQUARE, (HOLE,))) == pytest.approx(9_900)
    assert polygon_part_area(PolygonPart(SQUARE)) == pytest.approx(10_000)


def test_anillo_abierto_o_corto_falla() -> None:
    with pytest.raises(ValueError):
        PolygonPart(SQUARE[:-1])
    with pytest.raises(ValueError):
        PolygonPart(SQUARE, (HOLE[:3],))

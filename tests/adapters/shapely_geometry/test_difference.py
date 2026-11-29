import pytest

from parcel_intel.adapters.shapely_geometry.difference import ShapelyPolygonDifference
from parcel_intel.domain.geometry import Geometry


def rect(x0: float, y0: float, x1: float, y1: float, srid: int = 25830) -> Geometry:
    return Geometry(rings=(((x0, y0), (x0, y1), (x1, y1), (x1, y0), (x0, y0)),), srid=srid)


def test_identicas_dan_cero() -> None:
    assert ShapelyPolygonDifference().symmetric_difference_area(
        rect(0, 0, 10, 10), rect(0, 0, 10, 10)
    ) == pytest.approx(0.0)


def test_lado_desplazado() -> None:
    # Oráculo a mano: 2 m × 10 m.
    assert ShapelyPolygonDifference().symmetric_difference_area(
        rect(0, 0, 300, 10), rect(0, 0, 302, 10)
    ) == pytest.approx(20.0)


def test_multiparte_y_vacia() -> None:
    two = Geometry(rings=(*rect(0, 0, 10, 10).rings, *rect(20, 0, 30, 5).rings), srid=25830)
    assert ShapelyPolygonDifference().symmetric_difference_area(
        two, Geometry(rings=(), srid=25830)
    ) == pytest.approx(150.0)


def test_partes_solapadas_se_reparan() -> None:
    overlapping = Geometry(rings=(*rect(0, 0, 10, 10).rings, *rect(5, 0, 15, 10).rings), srid=1)
    assert ShapelyPolygonDifference().symmetric_difference_area(
        overlapping, rect(0, 0, 15, 10, srid=1)
    ) == pytest.approx(0.0)


def test_srid_distinto() -> None:
    with pytest.raises(ValueError, match="srid distinto"):
        ShapelyPolygonDifference().symmetric_difference_area(
            rect(0, 0, 1, 1), rect(0, 0, 1, 1, 4258)
        )

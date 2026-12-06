import pytest

from parcel_intel.adapters.shapely_geometry import ShapelyPolygonPartClipper
from parcel_intel.domain.geometry import Geometry, PolygonPart, ring_signed_area

OUTER = ((0.0, 0.0), (0.0, 100.0), (100.0, 100.0), (100.0, 0.0), (0.0, 0.0))  # horario
HOLE = ((10.0, 10.0), (20.0, 10.0), (20.0, 20.0), (10.0, 20.0), (10.0, 10.0))  # antihorario
BOUNDARY = Geometry(
    rings=(((-5.0, -5.0), (150.0, -5.0), (150.0, 150.0), (-5.0, 150.0), (-5.0, -5.0)),),
    srid=25830,
)


def test_orienta_exterior_antihorario_y_huecos_horarios_y_es_determinista() -> None:
    clipper = ShapelyPolygonPartClipper()
    (part,) = clipper.clip_parts((PolygonPart(OUTER, (HOLE,)),), BOUNDARY, 25830)
    assert ring_signed_area(part.exterior) > 0
    assert ring_signed_area(part.holes[0]) < 0
    assert part.exterior[0] == min(part.exterior)
    assert clipper.clip_parts((PolygonPart(OUTER, (HOLE,)),), BOUNDARY, 25830) == (part,)


def test_srid_distinto_falla_y_fuera_del_limite_es_vacio() -> None:
    clipper = ShapelyPolygonPartClipper()
    with pytest.raises(ValueError):
        clipper.clip_parts((PolygonPart(OUTER),), BOUNDARY, 4258)
    far = Geometry(
        rings=(((500.0, 500.0), (600.0, 500.0), (600.0, 600.0), (500.0, 500.0)),), srid=25830
    )
    assert clipper.clip_parts((PolygonPart(OUTER),), far, 25830) == ()

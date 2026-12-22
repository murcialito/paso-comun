from parcel_intel.adapters.shapely_geometry.enclosed_faces import ShapelyEnclosedFaces
from parcel_intel.domain.geometry import Line


def _square(x: float) -> Line:
    return ((x, 0.0), (x + 10.0, 0.0), (x + 10.0, 10.0), (x, 10.0), (x, 0.0))


def test_sin_lineas_ninguna_cara() -> None:
    assert ShapelyEnclosedFaces().enclosed_faces([]) == ()


def test_dos_cuadrados_ordenados_y_lineas_sueltas_no_dan_cara() -> None:
    faces = ShapelyEnclosedFaces().enclosed_faces(
        [_square(100.0), _square(0.0), ((500.0, 0.0), (600.0, 0.0))]
    )
    assert len(faces) == 2
    assert min(p[0] for p in faces[0].exterior) == 0.0


def test_anillo_cerrado_por_dos_lineas_que_se_tocan() -> None:
    a = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0))
    b = ((10.0, 10.0), (0.0, 10.0), (0.0, 0.0))
    [face] = ShapelyEnclosedFaces().enclosed_faces([a, b])
    assert len(face.exterior) == 5

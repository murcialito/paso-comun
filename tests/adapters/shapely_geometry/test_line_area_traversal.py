"""Tests de `ShapelyLineAreaTraversal` (historia #1021, ADR 0170). Geometrías inventadas."""

import pytest

from parcel_intel.adapters.shapely_geometry import ShapelyLineAreaTraversal
from parcel_intel.domain.geometry import MultiLineGeometry, PolygonPart

X0, Y0 = 465000.0, 4440000.0


def _rect(x0: float, y0: float, x1: float, y1: float) -> PolygonPart:
    ring = ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))
    return PolygonPart(tuple((X0 + x, Y0 + y) for x, y in ring))


def _line(*parts: tuple[tuple[float, float], ...], srid: int = 25830) -> MultiLineGeometry:
    return MultiLineGeometry(
        tuple(tuple((X0 + x, Y0 + y) for x, y in part) for part in parts), srid
    )


# Una zona de 20 m de ancho en x 0..20, alta de y -500 a 500.
ZONE = (_rect(0, -500, 20, 500),)


def _one(line: MultiLineGeometry, band: float = 150.0) -> tuple[float, bool]:
    (found,) = ShapelyLineAreaTraversal().traversals([line], [ZONE], band, 25830)
    return found.band_m, found.crosses


def test_cruce_perpendicular_cuenta_banda_y_cruza() -> None:
    band, crosses = _one(_line(((-300, 0), (320, 0))))
    assert crosses
    assert band == pytest.approx(20 + 2 * 150)  # zona más 150 m a cada lado


def test_tramo_que_acaba_dentro_no_cruza() -> None:
    assert _one(_line(((-300, 0), (10, 0))))[1] is False


def test_tramo_que_acaba_en_el_borde_no_cruza() -> None:
    assert _one(_line(((-300, 0), (0, 0))))[1] is False
    assert _one(_line(((-300, 0), (20, 0))))[1] is False  # acaba en el borde opuesto


def test_contacto_en_un_punto_no_cruza() -> None:
    band, crosses = _one(_line(((-300, 0), (0, 0), (-300, 100))))
    assert crosses is False
    assert band > 0.0


def test_roce_de_esquina_entra_y_sale_si_cruza() -> None:
    # Entra por la izquierda y sale por la misma cara: dos trozos fuera, extremos fuera.
    assert _one(_line(((-100, 0), (10, 0), (-100, 30))))[1] is True


def test_multilinea_con_una_parte_que_acaba_dentro_no_cruza() -> None:
    assert _one(_line(((-300, 0), (320, 0)), ((-300, 50), (10, 50))))[1] is False


def test_linea_lejos_no_toca_ni_cuenta() -> None:
    assert _one(_line(((1000, 0), (1200, 0)))) == (0.0, False)


def test_sin_zonas_y_srid_o_banda_invalidos() -> None:
    adapter = ShapelyLineAreaTraversal()
    line = _line(((-300, 0), (320, 0)))
    assert adapter.traversals([line], [], 150.0, 25830)[0].crosses is False
    assert adapter.traversals([line], [], 150.0, 25830)[0].band_m == 0.0
    with pytest.raises(ValueError):
        adapter.traversals([_line(((0, 0), (1, 1)), srid=4326)], [ZONE], 150.0, 25830)
    with pytest.raises(ValueError):
        adapter.traversals([line], [ZONE], 150.0, 4326)
    with pytest.raises(ValueError):
        adapter.traversals([line], [ZONE], -1.0, 25830)

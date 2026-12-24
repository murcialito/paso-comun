"""`ShapelyStretchFootprint` (historia #954, ADR 0165): píxeles puros de la franja de un tramo y
de sus colindantes, con rejillas sintéticas calculadas a mano."""

import pytest

from parcel_intel.adapters.shapely_geometry.stretch_footprint import ShapelyStretchFootprint
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.sentinel_ndvi_signal import StretchFootprint
from tests.cut_signal_support import rect

LINE = ((0.0, 10.0), (500.0, 10.0))
STRIP = rect(0, 0, 500, 20)


def _footprint(
    stretch: tuple[tuple[float, float], ...] = LINE,
    route: list[Geometry] | None = None,
    all_strips: list[Geometry] | None = None,
    parcels: list[Geometry] | None = None,
) -> StretchFootprint:
    route = [STRIP] if route is None else route
    return ShapelyStretchFootprint().footprint(
        stretch, route, route if all_strips is None else all_strips, parcels or []
    )


def test_franja_y_colindantes_con_recuentos_a_mano() -> None:
    # Franja 500 x 20: 50 x 2 píxeles. Parcela y ∈ [-100, 0]: tras la exclusión de 10 m quedan
    # y ∈ [-100, -10] = 9 filas (j -10..-2) x 50 columnas.
    result = _footprint(parcels=[rect(0, -100, 500, 0)])
    assert result.strip_area_m2 == pytest.approx(10000.0)
    assert result.strip_pixels == {(i, j) for i in range(50) for j in range(2)}
    assert result.neighbour_pixels == {(i, j) for i in range(50) for j in range(-10, -1)}
    assert result.neighbour_parcels == 1
    assert not result.strip_pixels & result.neighbour_pixels


def test_ca2_pixel_mezclado_no_cuenta_y_pixel_puro_con_centro_cerca_del_borde_si() -> None:
    # Franja 40 x 20 con una muesca triangular (5,20)-(12,20)-(12,13): el píxel (0, 1) =
    # [0,10] x [10,20] tiene tres esquinas dentro y la de (10,20) fuera; el (1, 1) también la
    # pierde en parte. El (0, 0) = [0,10] x [0,10] tiene el centro a 5 m del borde (< 7,07 m)
    # y el cuadrado entero dentro: es puro.
    notched = Geometry(
        rings=(
            (
                (0.0, 0.0), (40.0, 0.0), (40.0, 20.0), (12.0, 20.0), (12.0, 13.0), (5.0, 20.0),
                (0.0, 20.0), (0.0, 0.0),
            ),
        ),
        srid=25830,
    )  # fmt: skip
    result = _footprint(stretch=((0.0, 10.0), (40.0, 10.0)), route=[notched])
    assert (0, 0) in result.strip_pixels
    assert (0, 1) not in result.strip_pixels and (1, 1) not in result.strip_pixels
    # Quedan 6 de los 8 píxeles: (0, 1) y (1, 1) son mezclados.
    assert result.strip_pixels == {(0, 0), (1, 0), (2, 0), (3, 0), (2, 1), (3, 1)}


def test_ca2_segunda_via_junto_a_la_parcela_excluye_sus_pixeles() -> None:
    other = rect(0, -60, 500, -40)  # otra vía pecuaria sobre la parcela colindante
    result = _footprint(parcels=[rect(0, -100, 500, 0)], all_strips=[STRIP, other])
    # Fuera de y ∈ [-70, -30]: quedan y ∈ [-100, -70] (3 filas) e y ∈ [-30, -10] (2 filas).
    expected = {(i, j) for i in range(50) for j in (*range(-10, -7), -3, -2)}
    assert result.neighbour_pixels == expected
    assert result.neighbour_parcels == 1


def test_parcela_que_no_toca_la_franja_no_es_colindante_y_la_que_toca_a_1_m_si() -> None:
    far = rect(0, -100, 500, -1.5)  # a 1,5 m
    near = rect(0, -100, 500, -1.0)  # a 1 m: toca (<= TOUCH_M)
    assert _footprint(parcels=[far]).neighbour_parcels == 0
    assert _footprint(parcels=[near]).neighbour_parcels == 1


def test_banda_de_110_m_recorta_las_colindantes() -> None:
    result = _footprint(parcels=[rect(0, -300, 500, 0)])
    rows = {j for _, j in result.neighbour_pixels}
    assert min(rows) == -11 and max(rows) == -2  # y ≥ -110 y y ≤ -10 en cuadrados enteros
    assert len(result.neighbour_pixels) == 50 * 10


def test_pasillo_de_50_m_recorta_la_franja_al_tramo() -> None:
    # Tramo de x ∈ [100, 200]; extremos planos: la franja es x ∈ [100, 200] (50 m a cada lado
    # en la perpendicular, no en la dirección del tramo).
    result = _footprint(stretch=((100.0, 10.0), (200.0, 10.0)))
    assert result.strip_pixels == {(i, j) for i in range(10, 20) for j in range(2)}
    assert result.strip_area_m2 == pytest.approx(2000.0)


def test_vacio_sin_via_o_sin_tramo() -> None:
    empty: tuple[float, frozenset[tuple[int, int]], frozenset[tuple[int, int]], int] = (
        0.0,
        frozenset(),
        frozenset(),
        0,
    )
    for result in (_footprint(route=[]), _footprint(stretch=((0.0, 0.0),))):
        assert (
            result.strip_area_m2,
            result.strip_pixels,
            result.neighbour_pixels,
            result.neighbour_parcels,
        ) == empty


def test_otro_srid_falla() -> None:
    foreign = Geometry(rings=STRIP.rings, srid=4326)
    with pytest.raises(ValueError, match="EPSG:4326"):
        _footprint(route=[foreign])
    with pytest.raises(ValueError, match="EPSG:4326"):
        _footprint(parcels=[foreign])

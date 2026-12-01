"""`ShapelyParcelStripCover` (historia #443): prioridad, erosión tras la unión, multiparte,
reparación y contrato de errores."""

import math

import pytest

from parcel_intel.adapters.shapely_geometry import ShapelyParcelStripCover
from parcel_intel.domain.geometry import Geometry
from tests.cut_signal_support import rect

COVER = ShapelyParcelStripCover()
STRIP = rect(0, 0, 500, 20)


def test_franja_vacia_da_todo_cero() -> None:
    cover = COVER.cover(Geometry((), 25830), [rect(0, 0, 1, 1)], [], [], 3.0)
    assert cover.strip_area_m2 == 0.0 and cover.core_m2 == 0.0
    assert cover.non_road_parcel_count == 0


@pytest.mark.parametrize("tolerance", [-1.0, math.nan, math.inf])
def test_tolerancia_no_valida(tolerance: float) -> None:
    with pytest.raises(ValueError, match="tolerancia"):
        COVER.cover(STRIP, [], [], [], tolerance)


def test_srid_distinto_en_cualquier_entrada() -> None:
    other = Geometry(STRIP.rings, 4326)
    cases: list[tuple[Geometry, list[Geometry], list[Geometry], list[Geometry]]] = [
        (other, [], [], []),
        (STRIP, [other], [], []),
        (STRIP, [], [other], []),
        (STRIP, [], [], [other]),
    ]
    for strip, road, non_road, rest in cases:
        with pytest.raises(ValueError, match="25830"):
            COVER.cover(strip, road, non_road, rest, 3.0)


def test_tolerancia_cero_el_nucleo_es_la_region_no_camino() -> None:
    cover = COVER.cover(STRIP, [rect(-100, 8, 600, 120)], [rect(-100, -100, 600, 8)], [], 0.0)
    assert cover.core_m2 == pytest.approx(4000.0)
    assert cover.non_road_m2 == pytest.approx(4000.0)


def test_erosionar_cada_parcela_por_separado_restaria_el_lindero() -> None:
    """La unión va antes de erosionar: dos fincas contiguas dan un núcleo continuo."""
    farms = [rect(-100, -100, 250, 120), rect(250, -100, 600, 120)]
    cover = COVER.cover(STRIP, [], farms, [], 3.0)
    assert cover.core_m2 == pytest.approx(10000.0)
    assert cover.largest_core_patch_m2 == pytest.approx(10000.0)
    assert cover.non_road_parcel_count == 2


def test_mayor_mancha_con_dos_manchas_separadas_por_un_camino() -> None:
    farms = [rect(-100, -100, 600, 120)]
    road = [rect(200, -100, 210, 120)]  # corta el núcleo en dos
    cover = COVER.cover(STRIP, road, farms, [], 3.0)
    # núcleo: x ∈ [0, 197] ∪ [213, 500] por todo el ancho
    assert cover.core_m2 == pytest.approx((197 + 287) * 20)
    assert cover.largest_core_patch_m2 == pytest.approx(287 * 20)
    assert cover.non_road_parcel_count == 1


def test_la_parcela_que_no_toca_el_nucleo_no_cuenta() -> None:
    farms = [rect(-100, -100, 600, 10), rect(-100, 18, 600, 120)]  # la 2.ª entra 2 m
    road = [rect(-100, 10, 600, 18)]
    cover = COVER.cover(STRIP, road, farms, [], 3.0)
    assert cover.non_road_parcel_count == 1
    assert cover.core_m2 == pytest.approx(500 * 7)


def test_prioridad_no_camino_sobre_otra_y_otra_no_erosiona_el_nucleo() -> None:
    cover = COVER.cover(STRIP, [], [rect(-100, -100, 600, 10)], [rect(-100, -100, 600, 20)], 3.0)
    assert cover.non_road_m2 == pytest.approx(5000.0)
    assert cover.other_m2 == pytest.approx(5000.0)
    assert cover.core_m2 == pytest.approx(500 * 7)  # el borde con «otra» sí erosiona


def test_franja_multiparte_y_parcela_multiparte() -> None:
    strip = Geometry(rect(0, 0, 100, 10).rings + rect(200, 0, 300, 10).rings, 25830)
    farm = Geometry(rect(-50, -50, 150, 60).rings + rect(150, -50, 350, 60).rings, 25830)
    cover = COVER.cover(strip, [], [farm], [], 3.0)
    assert cover.strip_area_m2 == pytest.approx(2000.0)
    assert cover.core_m2 == pytest.approx(2000.0)
    assert cover.largest_core_patch_m2 == pytest.approx(1000.0)
    assert cover.non_road_parcel_count == 1


def test_parcela_invalida_se_repara() -> None:
    bowtie = Geometry((((0, -10), (600, 30), (600, -10), (0, 30), (0, -10)),), 25830)
    cover = COVER.cover(STRIP, [], [bowtie], [], 0.0)
    assert 0 < cover.non_road_m2 <= cover.strip_area_m2

"""Marcador de un caso en el mapa del backoffice (historia #760, ADR 0134 §2)."""

import math

import pytest

from parcel_intel.domain.package_marker import MARKER_DECIMALS, marker_point, marker_problems


def test_mitad_de_longitud_de_una_linea_metrica() -> None:
    assert marker_point([[(0.0, 0.0), (10.0, 0.0), (10.0, 30.0)]], lonlat=False) == (10.0, 10.0)


def test_varias_lineas_se_recorren_en_orden_y_se_ignoran_las_de_un_punto() -> None:
    lines = [[(5.0, 5.0)], [(0.0, 0.0), (10.0, 0.0)], [(100.0, 0.0), (110.0, 0.0)]]
    assert marker_point(lines, lonlat=False) == (10.0, 0.0)


def test_sin_lineas_centro_del_cuadro_de_los_anillos_exteriores() -> None:
    polygon = [[(0.0, 0.0), (4.0, 0.0), (4.0, 2.0), (0.0, 0.0)], [(1.0, 1.0), (9.0, 9.0)]]
    assert marker_point([], [polygon], lonlat=False) == (2.0, 1.0)


def test_sin_nada_medible_none() -> None:
    assert marker_point([], lonlat=False) is None
    assert marker_point([[(1.0, 1.0), (1.0, 1.0)]], lonlat=False) is None


def test_lonlat_redondea_a_cinco_decimales_y_corrige_la_longitud() -> None:
    point = marker_point([[(-3.0, 40.0), (-3.0, 40.001), (-2.99, 40.001)]], lonlat=True)
    assert point is not None
    assert point == (round(point[0], MARKER_DECIMALS), round(point[1], MARKER_DECIMALS))
    # dx = 0,01° a 40° de latitud ≈ 0,00766 «grados de latitud»: la mitad cae en el 2.º tramo.
    assert point[1] == 40.001
    assert -3.0 < point[0] < -2.99


@pytest.mark.parametrize(
    "value",
    [None, [1.0], [1.0, "2"], [True, 1.0], [181.0, 0.0], [0.0, 91.0], [math.inf, 0.0]],
)
def test_problemas_del_centro_sin_valores(value: object) -> None:
    problems = marker_problems(value, "x.centro")
    assert problems and all(p.startswith("x.centro: ") for p in problems)
    assert all(str(value) not in p for p in problems if value is not None)


def test_centro_valido() -> None:
    assert marker_problems([-3.37901, 40.10052], "c") == []

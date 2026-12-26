"""Dirección de paso de un polígono (historia #1074, ADR 0178)."""

import math

from parcel_intel.domain.geometry import Geometry, Point
from parcel_intel.domain.polygon_direction import _length_in_disc, polygon_pass_direction


def _rect(cx: float, cy: float, length: float, width: float, angle_deg: float) -> Geometry:
    a = math.radians(angle_deg)
    ux, uy = math.cos(a), math.sin(a)
    nx, ny = -uy, ux
    hl, hw = length / 2.0, width / 2.0
    corners = [
        (cx - hl * ux - hw * nx, cy - hl * uy - hw * ny),
        (cx + hl * ux - hw * nx, cy + hl * uy - hw * ny),
        (cx + hl * ux + hw * nx, cy + hl * uy + hw * ny),
        (cx - hl * ux + hw * nx, cy - hl * uy + hw * ny),
    ]
    return Geometry(rings=((*corners, corners[0]),), srid=25830)


def _angle_to(direction: Point, angle_deg: float) -> float:
    a = math.radians(angle_deg)
    cos = abs(direction[0] * math.cos(a) + direction[1] * math.sin(a))
    return math.degrees(math.acos(min(1.0, cos)))


def test_rectangulo_largo_da_su_eje_dentro_y_fuera() -> None:
    for angle in (0.0, 30.0, 90.0, 135.0):
        shape = _rect(100.0, 100.0, 200.0, 6.0, angle)
        for point in ((100.0, 100.0), (101.0, 102.0)):
            direction = polygon_pass_direction(point, shape)
            assert direction is not None
            assert math.isclose(math.hypot(*direction), 1.0)
            assert _angle_to(direction, angle) < 1e-6


def test_remate_no_domina_cerca_de_la_punta() -> None:
    shape = _rect(0.0, 0.0, 400.0, 30.0, 0.0)
    for x in (150.0, 170.0, 185.0, 199.0):  # hacia el remate de 30 m
        direction = polygon_pass_direction((x, 0.0), shape)
        assert direction is None or _angle_to(direction, 0.0) < 45.0
    assert polygon_pass_direction((199.0, 0.0), shape) is None  # en la punta, sin dirección


def test_sin_aristas_en_la_ventana_o_sin_aristas() -> None:
    assert polygon_pass_direction((0.0, 0.0), Geometry(rings=(), srid=25830)) is None
    point_only = Geometry(rings=(((5.0, 5.0), (5.0, 5.0), (5.0, 5.0)),), srid=25830)
    assert polygon_pass_direction((0.0, 0.0), point_only) is None


def test_cuadrado_sin_direccion() -> None:
    assert polygon_pass_direction((0.0, 0.0), _rect(0.0, 0.0, 20.0, 20.0, 0.0)) is None


def test_corte_segmento_circulo() -> None:
    assert math.isclose(_length_in_disc((-50.0, 0.0), (50.0, 0.0), (0.0, 0.0), 25.0), 50.0)
    assert math.isclose(_length_in_disc((0.0, 0.0), (50.0, 0.0), (0.0, 0.0), 25.0), 25.0)
    assert _length_in_disc((0.0, 30.0), (50.0, 30.0), (0.0, 0.0), 25.0) == 0.0
    assert _length_in_disc((1.0, 1.0), (1.0, 1.0), (0.0, 0.0), 25.0) == 0.0
    assert math.isclose(_length_in_disc((-5.0, 0.0), (5.0, 0.0), (0.0, 0.0), 25.0), 10.0)

"""Pseudo-eje de franja con holgura al borde opuesto (historia #846, ADR 0147). Geometrías
SINTÉTICAS hechas a mano."""

import math

import pytest

from parcel_intel.domain.discrepancy import legacy_trail_samples, trail_samples
from parcel_intel.domain.discrepancy_criterion import STRIP_AXIS_CLEARANCE_M
from parcel_intel.domain.geometry import (
    Geometry,
    distance_point_to_shape,
    point_in_any_ring,
    ring_perimeter,
    ring_signed_area,
)
from parcel_intel.domain.strip_pseudo_axis import axis_offset_m, strip_axis_pieces


def _shape(*rings: tuple[tuple[float, float], ...]) -> Geometry:
    return Geometry(rings=rings, srid=25830)


TRIANGLE = _shape(((0.0, 0.0), (60.0, 0.0), (30.0, 200.0)))
RECT = _shape(((0.0, -10.0), (200.0, -10.0), (200.0, 10.0), (0.0, 10.0)))


def test_axis_offset_devuelve_h_si_la_seccion_es_ancha_o_no_hay_corte() -> None:
    h = 9.090909
    assert axis_offset_m(h, None) is h
    assert axis_offset_m(h, h + STRIP_AXIS_CLEARANCE_M) is h
    assert axis_offset_m(h, 100.0) is h


def test_axis_offset_deja_la_holgura_al_borde_opuesto() -> None:
    assert axis_offset_m(10.0, 8.0) == pytest.approx(7.0)  # t - 1
    assert axis_offset_m(10.0, 1.5) == pytest.approx(0.75)  # t / 2 por debajo de dos holguras
    assert axis_offset_m(10.0, 10.5) == pytest.approx(9.5)
    assert axis_offset_m(3.0, 3.5) == pytest.approx(2.5)  # nunca más que h


def test_rectangulo_sin_piezas_movidas_y_bit_a_bit() -> None:
    pieces = strip_axis_pieces(RECT)
    assert not any(piece.moved for piece in pieces)
    assert trail_samples(RECT) == legacy_trail_samples(RECT)


def test_el_vertice_agudo_deja_el_extremo_sobre_el_borde() -> None:
    pieces = strip_axis_pieces(TRIANGLE)
    apex = (30.0, 200.0)
    at_apex = [p for p in pieces if p.border_end == apex or p.border_start == apex]
    assert at_apex
    for piece in at_apex:
        offset = piece.end_offset_m if piece.border_end == apex else piece.start_offset_m
        assert offset == 0.0
    for sample in trail_samples(TRIANGLE):
        assert point_in_any_ring(sample.point, TRIANGLE.rings)
        for end in (sample.start, sample.end):
            assert distance_point_to_shape(end, TRIANGLE) <= STRIP_AXIS_CLEARANCE_M


def test_el_vertice_casi_recto_conserva_h() -> None:
    """Una esquina de 89,9°: el extremo a `h` queda a centímetros fuera, dentro de la
    holgura; no se mueve."""
    tilt = math.tan(math.radians(0.1)) * 20.0
    shape = _shape(((0.0, 0.0), (200.0, 0.0), (200.0 - tilt, 20.0), (0.0, 20.0)))
    pieces = strip_axis_pieces(shape)
    corner = (200.0, 0.0)
    [last] = [p for p in pieces if p.border_end == corner]
    assert last.end_offset_m == last.half_width_m


def test_mismo_numero_orden_y_peso_que_el_eje_anterior() -> None:
    for shape in (TRIANGLE, RECT):
        new, old = trail_samples(shape), legacy_trail_samples(shape)
        assert [(s.part, s.weight) for s in new] == [(s.part, s.weight) for s in old]


def test_la_seccion_del_punto_medio_es_la_de_strip_cover() -> None:
    from parcel_intel.domain.strip_cover import strip_sections

    pieces = strip_axis_pieces(TRIANGLE)
    for piece, section in zip(pieces, strip_sections(TRIANGLE), strict=True):
        if section is None:
            assert piece.mid_section_m is None or piece.mid_section_m > 150.0
        else:
            assert section.width_m == pytest.approx(piece.mid_section_m)
            assert section.border == piece.border_mid


# --- Límites conocidos (historia #931): el pseudo-eje no es el eje medio ---------------------

CABECERA_AGUDA = _shape(((0.0, -35.0), (400.0, -35.0), (360.0, 35.0), (0.0, 35.0)))


def franja_con_perimetro_inflado() -> Geometry:
    """Franja recta de 80 m de ancho (semiancho 40 m) con diez ranuras de 0,2 m x 30 m en el
    lado inferior: casi no quitan área pero inflan el perímetro, así que `h` queda en ~20 m."""
    ring: list[tuple[float, float]] = [(0.0, -40.0)]
    for k in range(10):
        x = 20.0 + k * 38.0
        ring += [(x, -40.0), (x, -10.0), (x + 0.2, -10.0), (x + 0.2, -40.0)]
    ring += [(400.0, -40.0), (400.0, 40.0), (0.0, 40.0)]
    return _shape(tuple(ring))


def test_cabecera_aguda_las_muestras_quedan_en_la_franja_y_cerca_del_eje() -> None:
    samples = trail_samples(CABECERA_AGUDA)
    assert samples
    for sample in samples:
        assert distance_point_to_shape(sample.point, CABECERA_AGUDA) <= 1.0
        assert abs(sample.point[1]) <= 35.0 + 1.0  # semianchura + 1 m del eje central (y = 0)


def test_cabecera_aguda_incluye_piezas_pegadas_al_borde() -> None:
    cabecera = [s for s in trail_samples(CABECERA_AGUDA) if max(s.start[0], s.end[0]) > 385.0]
    assert cabecera
    pegadas = [
        s
        for s in cabecera
        if distance_point_to_shape(s.start, CABECERA_AGUDA) <= 1.0
        and distance_point_to_shape(s.end, CABECERA_AGUDA) <= 1.0
    ]
    assert pegadas
    # La pieza transversal: va de la zona central al borde de la punta, no paralela al eje.
    assert any(abs(s.end[1] - s.start[1]) >= 5.0 for s in cabecera)


def test_cuerpo_con_ancho_local_mayor_que_dos_h_se_desplaza_semiancho_menos_h() -> None:
    shape = franja_con_perimetro_inflado()
    ring = shape.rings[0]
    h = abs(ring_signed_area(ring)) / ring_perimeter(ring)
    assert 2.0 * h < 80.0  # el ancho local (80 m) supera 2·h
    samples = trail_samples(shape)
    assert all(point_in_any_ring(s.point, shape.rings) for s in samples)
    superior = [s for s in samples if s.start[1] == s.end[1] and s.point[1] > 15.0]
    assert len(superior) > 50
    for sample in superior:
        assert abs(sample.point[1]) == pytest.approx(40.0 - h, abs=0.5)

"""Parecido entre multilíneas (historia #804, ADR 0140). Líneas SINTÉTICAS en EPSG:25830."""

import math
import random

import pytest

from parcel_intel.domain.geometry import MultiLineGeometry, distance_point_to_shape
from parcel_intel.domain.line_similarity import hausdorff_m, mutual_overlap, overlap_fraction

X0, Y0 = 460000.0, 4440000.0


def line(*points: tuple[float, float], srid: int = 25830) -> MultiLineGeometry:
    return MultiLineGeometry(lines=(tuple((X0 + x, Y0 + y) for x, y in points),), srid=srid)


def multi(*parts: tuple[tuple[float, float], ...]) -> MultiLineGeometry:
    return MultiLineGeometry(
        lines=tuple(tuple((X0 + x, Y0 + y) for x, y in part) for part in parts), srid=25830
    )


def test_paralelas_a_5_m() -> None:
    a = line((0, 0), (1000, 0))
    b = line((0, 5), (1000, 5))
    assert mutual_overlap(a, b, 10.0, 1.0) == pytest.approx(1.0, abs=0.01)
    assert hausdorff_m(a, b, 1.0) == pytest.approx(5.0, abs=1.0)


def test_una_sobresale_150_m_por_un_extremo() -> None:
    a = line((0, 0), (1000, 0))
    b = line((0, 0), (1150, 0))
    assert overlap_fraction(a, b, 10.0, 1.0) == pytest.approx(1.0, abs=0.01)
    # De los 1150 m de b, los 1000 de a y 10 m más (la tolerancia) quedan cerca.
    assert overlap_fraction(b, a, 10.0, 1.0) == pytest.approx(1010 / 1150, abs=0.01)
    assert mutual_overlap(a, b, 10.0, 1.0) == pytest.approx(1010 / 1150, abs=0.01)
    assert hausdorff_m(a, b, 1.0) == pytest.approx(150.0, abs=1.0)


def test_multilinea_de_dos_partes() -> None:
    a = multi(((0, 0), (100, 0)), ((200, 0), (300, 0)))
    b = line((0, 0), (300, 0))
    assert overlap_fraction(a, b, 10.0, 1.0) == pytest.approx(1.0, abs=0.01)
    assert overlap_fraction(b, a, 10.0, 1.0) == pytest.approx(220 / 300, abs=0.01)
    assert hausdorff_m(a, b, 1.0) == pytest.approx(50.0, abs=1.0)


def test_lejos_no_solapan() -> None:
    a = line((0, 0), (100, 0))
    b = line((0, 500), (100, 500))
    assert mutual_overlap(a, b, 10.0, 1.0) == 0.0
    assert hausdorff_m(a, b, 1.0) == pytest.approx(500.0, abs=1.0)


def test_sin_longitud_da_cero_e_infinito() -> None:
    empty = MultiLineGeometry(lines=(((X0, Y0),),), srid=25830)
    a = line((0, 0), (100, 0))
    assert overlap_fraction(empty, a, 10.0, 1.0) == 0.0
    assert overlap_fraction(a, empty, 10.0, 1.0) == 0.0
    assert hausdorff_m(a, empty, 1.0) == math.inf


def test_exige_epsg_25830_y_paso_positivo() -> None:
    a = line((0, 0), (100, 0))
    with pytest.raises(ValueError):
        mutual_overlap(a, line((0, 0), (1, 0), srid=4326), 10.0, 1.0)
    with pytest.raises(ValueError):
        hausdorff_m(a, line((0, 0), (1, 0), srid=4326), 1.0)
    with pytest.raises(ValueError):
        overlap_fraction(a, a, 10.0, 0.0)


def test_la_rejilla_da_lo_mismo_que_la_busqueda_exhaustiva() -> None:
    """Líneas quebradas al azar (semilla fija): el Hausdorff y el solape coinciden con los de
    `distance_point_to_shape` sobre todos los segmentos (la rejilla solo acelera)."""
    rng = random.Random(804)
    for _ in range(5):
        a = line(*((i * 40.0, rng.uniform(-30, 30)) for i in range(25)))
        b = line(*((i * 55.0 + 3, rng.uniform(-60, 60)) for i in range(18)))

        def dense(shape: MultiLineGeometry) -> list[tuple[float, float]]:
            out = []
            for (ax, ay), (bx, by) in zip(shape.lines[0], shape.lines[0][1:], strict=False):
                n = max(1, math.ceil(math.hypot(bx - ax, by - ay)))
                out += [(ax + i / n * (bx - ax), ay + i / n * (by - ay)) for i in range(n + 1)]
            return out

        brute = max(
            max(distance_point_to_shape(p, b) for p in dense(a)),
            max(distance_point_to_shape(p, a) for p in dense(b)),
        )
        assert hausdorff_m(a, b, 1.0) == pytest.approx(brute, abs=1e-9)
        pieces = []
        for (ax, ay), (bx, by) in zip(a.lines[0], a.lines[0][1:], strict=False):
            n = math.ceil(math.hypot(bx - ax, by - ay))
            for i in range(n):
                t = (i + 0.5) / n
                point = (ax + t * (bx - ax), ay + t * (by - ay))
                pieces.append((math.hypot(bx - ax, by - ay) / n, point))
        covered = math.fsum(w for w, p in pieces if distance_point_to_shape(p, b) <= 10.0)
        total = math.fsum(w for w, _ in pieces)
        assert overlap_fraction(a, b, 10.0, 1.0) == pytest.approx(covered / total, abs=1e-12)


def test_es_simetrico_y_determinista() -> None:
    a = line((0, 0), (300, 40), (700, 10))
    b = line((5, 4), (310, 35), (650, 12))
    assert mutual_overlap(a, b, 10.0, 1.0) == mutual_overlap(b, a, 10.0, 1.0)
    assert hausdorff_m(a, b, 1.0) == hausdorff_m(b, a, 1.0)

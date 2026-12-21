"""Secciones transversales y cubrimiento por franja (historia #542, ADR 0102; Diseño §10).
Geometrías SINTÉTICAS hechas a mano (lección de la historia 0014): varias partes, hueco,
anillo degenerado, arista de longitud 0, cabecera sin sección y racha cíclica."""

import math

import pytest

from parcel_intel.domain.discrepancy import trail_samples
from parcel_intel.domain.discrepancy_criterion import (
    STRIP_COVER_MIN_ALIGNED_M,
    STRIP_SECTION_MAX_M,
)
from parcel_intel.domain.geometry import (
    Geometry,
    MultiLineGeometry,
    Point,
    ring_perimeter,
    ring_signed_area,
)
from parcel_intel.domain.strip_cover import strip_cover, strip_parts, strip_sections
from parcel_intel.domain.strip_pseudo_axis import strip_axis_pieces


def _rect(x0: float, y0: float, x1: float, y1: float) -> tuple[Point, ...]:
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))


def _lines(*parts: tuple[Point, ...]) -> MultiLineGeometry:
    return MultiLineGeometry(lines=parts, srid=25830)


WIDE = _rect(0.0, -30.0, 400.0, 30.0)

# Dos anillos exteriores, un hueco, un anillo degenerado (área 0), uno de 2 puntos y una
# arista de longitud 0 (vértice repetido en el primero).
MESSY = Geometry(
    rings=(
        ((0.0, -30.0), (200.0, -30.0), (200.0, -30.0), (400.0, -30.0), (400.0, 30.0), (0.0, 30.0)),
        _rect(0.0, 1000.0, 400.0, 1060.0),
        _rect(150.0, -20.0, 250.0, 5.0),
        ((0.0, 500.0), (10.0, 500.0), (20.0, 500.0)),
        ((0.0, 600.0), (10.0, 600.0)),
    ),
    srid=25830,
)


def test_las_secciones_van_alineadas_con_las_muestras_del_pseudo_eje() -> None:
    """Misma cantidad y mismo orden que `trail_samples`; `border + mid_offset_m·ν ==
    sample.point` (historia #846; antes `border + h·ν`, que sigue valiendo donde la pieza no se
    mueve), peso = 0,5 × la longitud de la pieza y la misma parte, también con hueco, anillo
    degenerado y arista de longitud 0."""
    samples = trail_samples(MESSY)
    pieces = strip_axis_pieces(MESSY)
    sections = strip_sections(MESSY)
    parts = strip_parts(MESSY)
    assert len(sections) == len(samples) == len(parts)
    assert parts == tuple(sample.part for sample in samples)
    # Los anillos degenerado y de 2 puntos no aportan muestras.
    assert set(parts) == {0, 1, 2}
    half_width = {
        part: abs(ring_signed_area(MESSY.rings[part])) / ring_perimeter(MESSY.rings[part])
        for part in (0, 1, 2)
    }
    with_section = 0
    for sample, section, piece in zip(samples, sections, pieces, strict=True):
        if section is None:
            continue
        with_section += 1
        h = half_width[sample.part]
        assert piece.half_width_m == h
        offset = piece.mid_offset_m
        assert offset == h or offset < h
        bx, by = section.border
        nx, ny = section.normal
        assert (bx + offset * nx, by + offset * ny) == pytest.approx(sample.point, abs=1e-9)
        assert 0.5 * section.piece_length_m == pytest.approx(sample.weight, abs=1e-12)
        assert math.hypot(nx, ny) == pytest.approx(1.0)
        assert 0.0 < section.width_m <= STRIP_SECTION_MAX_M
    assert with_section > 0


def test_la_arista_de_longitud_0_no_cambia_las_muestras() -> None:
    clean = Geometry(rings=(WIDE,), srid=25830)
    repeated = Geometry(rings=(MESSY.rings[0],), srid=25830)

    def rounded(shape: Geometry) -> list[tuple[float, float]]:
        return [(round(s.point[0], 6), round(s.point[1], 6)) for s in trail_samples(shape)]

    assert rounded(repeated) == rounded(clean)
    assert len(strip_sections(repeated)) == len(strip_sections(clean))


def test_la_seccion_va_de_borde_a_borde_y_el_hueco_la_corta() -> None:
    """Desde el borde sur, la sección llega al borde norte (60 m); sobre el hueco, al
    borde del hueco (10 m)."""
    shape = Geometry(rings=(WIDE, _rect(150.0, -20.0, 250.0, 5.0)), srid=25830)
    samples = trail_samples(shape)
    sections = strip_sections(shape)
    south = {
        round(s.border[0], 1): s.width_m
        for s, sample in zip(sections, samples, strict=True)
        if s is not None and sample.part == 0 and s.border[1] == -30.0
    }
    assert south[52.5] == pytest.approx(60.0)
    assert south[202.5] == pytest.approx(10.0)


def test_la_cabecera_no_tiene_seccion() -> None:
    """En una franja de 60 × 400 m, el rayo desde una cabecera recorre 400 m (> 150 m)."""
    shape = Geometry(rings=(WIDE,), srid=25830)
    for section, sample in zip(strip_sections(shape), trail_samples(shape), strict=True):
        head = sample.start[0] == sample.end[0]  # arista vertical: cabecera
        assert (section is None) == head


def _covered_points(ring: tuple[Point, ...], road: MultiLineGeometry) -> set[tuple[float, float]]:
    shape = Geometry(rings=(ring,), srid=25830)
    sections = strip_sections(shape)
    cover = strip_cover(sections, strip_parts(shape), [(7, road)], 5.0)
    return {
        (round(s.border[0], 6), round(s.border[1], 6))
        for s, covered in zip(sections, cover.covered, strict=True)
        if covered and s is not None
    }


def test_la_racha_es_ciclica_y_cruza_el_final_del_anillo() -> None:
    """Un tramo alineado de 30 m (≥ 25 m) centrado en el vértice inicial del anillo: la racha
    cruza el final del anillo y se cuenta entera; partida en dos (15 + 15 m) no llegaría."""
    assert STRIP_COVER_MIN_ALIGNED_M == 25.0
    road = _lines(((185.0, -20.0), (215.0, -20.0)))
    # Anillo que empieza a mitad del borde sur: la última arista y la primera son colineales.
    rotated = ((200.0, -30.0), (400.0, -30.0), (400.0, 30.0), (0.0, 30.0), (0.0, -30.0))
    covered = _covered_points(rotated, road)
    south = {p for p in covered if p[1] == -30.0}
    assert south == {(x, -30.0) for x in (187.5, 192.5, 197.5, 202.5, 207.5, 212.5)}
    # La primera y la última muestra del anillo están en la racha.
    sections = strip_sections(Geometry(rings=(rotated,), srid=25830))
    first, last = sections[0], sections[-1]
    assert first is not None and last is not None
    assert (first.border[0], last.border[0]) == (202.5, 197.5)
    # El mismo trazado con el anillo empezando en otro vértice da las mismas muestras cubiertas.
    assert covered == _covered_points(WIDE, road)


def test_una_racha_corta_no_cubre_y_las_contrapartes_implicadas() -> None:
    shape = Geometry(rings=(WIDE,), srid=25830)
    sections = strip_sections(shape)
    parts = strip_parts(shape)
    short = strip_cover(sections, parts, [(3, _lines(((190.0, 20.0), (210.0, 20.0))))], 5.0)
    assert not any(short.covered) and short.counterpart_indices == frozenset()
    long = strip_cover(
        sections,
        parts,
        [(3, _lines(((40.0, 20.0), (360.0, 20.0)))), (4, _lines(((0.0, 900.0), (9.0, 900.0))))],
        5.0,
    )
    assert any(long.covered) and long.counterpart_indices == frozenset({3})
    assert strip_cover(sections, parts, [], 5.0).covered == (False,) * len(sections)
    with pytest.raises(ValueError):
        strip_cover(sections, parts[:-1], [], 5.0)

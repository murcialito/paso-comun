"""Esqueleto de Voronoi de una parte de franja (historia #458, ADR 0091)."""

import pytest

from parcel_intel.adapters.shapely_geometry.strip_skeleton import ShapelyStripSkeleton
from parcel_intel.domain.strip_axis import part_path
from parcel_intel.ports.errors import StripSkeletonUnavailableError

X, Y = 460000.0, 4436000.0
RECT = ((X, Y - 10), (X + 300, Y - 10), (X + 300, Y + 10), (X, Y + 10), (X, Y - 10))


def test_aristas_dentro_redondeadas_y_ordenadas() -> None:
    edges = ShapelyStripSkeleton().skeleton(RECT, 2.0)
    assert edges == tuple(sorted(edges))
    for a, b in edges:
        assert a < b
        for x, y in (a, b):
            assert round(x, 2) == x and round(y, 2) == y
            assert X - 0.01 <= x <= X + 300.01 and Y - 10.01 <= y <= Y + 10.01
    path = part_path(edges, 20.0)
    assert isinstance(path, tuple)
    # El eje recorre la franja por el centro, salvo las ramas de cada tapa hacia una esquina.
    assert all(abs(y - Y) < 0.5 for x, y in path if X + 15 <= x <= X + 285)
    assert path[-1][0] - path[0][0] > 290.0


def test_es_determinista_aunque_el_anillo_empiece_en_otro_vertice() -> None:
    skeleton = ShapelyStripSkeleton()
    rotated = (*RECT[2:-1], *RECT[:2], RECT[2])
    assert skeleton.skeleton(RECT, 2.0) == skeleton.skeleton(rotated, 2.0)


def test_parte_no_utilizable() -> None:
    skeleton = ShapelyStripSkeleton()
    with pytest.raises(StripSkeletonUnavailableError):
        skeleton.skeleton(((X, Y), (X + 1, Y)), 2.0)
    # Pajarita: make_valid da dos polígonos.
    bowtie = ((X, Y), (X + 100, Y + 100), (X + 100, Y), (X, Y + 100), (X, Y))
    with pytest.raises(StripSkeletonUnavailableError):
        skeleton.skeleton(bowtie, 2.0)

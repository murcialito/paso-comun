"""Ventanas de las imágenes de revisión (historia #760, ADR 0134 §4)."""

import pytest

from parcel_intel.domain.comparison_image import (
    MAX_WINDOWS_PER_STRETCH,
    DegenerateStretchError,
    comparison_windows,
)
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.review_imagery import MAX_REVIEW_WINDOWS, review_windows


def _line(length_m: float) -> MultiLineGeometry:
    return MultiLineGeometry((((450000.0, 4430000.0), (450000.0 + length_m, 4430000.0)),), 25830)


def test_tramo_corto_mismas_ventanas_que_la_comparacion() -> None:
    stretch = _line(300)
    windows, truncated = review_windows(stretch)
    assert windows == comparison_windows(stretch) and not truncated


def test_tramo_largo_cuatro_primeras_y_recortado() -> None:
    stretch = _line(20_000)
    assert comparison_windows(stretch) is None
    windows, truncated = review_windows(stretch)
    assert truncated and len(windows) == MAX_REVIEW_WINDOWS == MAX_WINDOWS_PER_STRETCH
    assert [w.min_x for w in windows] == sorted(w.min_x for w in windows)


def test_justo_cuatro_ventanas_no_recorta() -> None:
    for length in range(1000, 3000, 50):
        stretch = _line(length)
        windows, truncated = review_windows(stretch)
        expected = comparison_windows(stretch)
        if expected is not None:
            assert windows == expected and not truncated
        else:
            assert truncated and len(windows) == MAX_REVIEW_WINDOWS


def test_tramo_degenerado() -> None:
    with pytest.raises(DegenerateStretchError):
        review_windows(MultiLineGeometry((((1.0, 1.0),),), 25830))

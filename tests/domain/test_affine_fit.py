"""Ajuste afín por pares (historia #308): `solve_affine` y `fit_affine_pairs`."""

import math

import pytest

from parcel_intel.domain.affine_fit import (
    DegenerateAffineError,
    PixelTarget,
    fit_affine_pairs,
    solve_affine,
)


def _exact(points: list[tuple[float, float]]) -> list[PixelTarget]:
    # x = 100 + 2·col + 0,5·row ; y = 300 − 0,25·col − 3·row
    return [
        PixelTarget(f"P{k}", col, row, (100 + 2 * col + 0.5 * row, 300 - 0.25 * col - 3 * row))
        for k, (col, row) in enumerate(points)
    ]


SQUARE = [(0.0, 0.0), (10.0, 0.0), (0.0, 10.0), (10.0, 10.0), (5.0, 3.0)]


def test_solve_affine_recupera_la_afin_exacta() -> None:
    t = solve_affine(_exact(SQUARE))
    assert (t.a, t.b, t.c) == pytest.approx((100, 2, 0.5))
    assert (t.d, t.e, t.f) == pytest.approx((300, -0.25, -3))


def test_fit_affine_pairs_sin_ruido_da_residuos_nulos_en_orden() -> None:
    fit = fit_affine_pairs(_exact(SQUARE), 4)
    assert fit.n == 5
    assert fit.rmse_m == pytest.approx(0, abs=1e-9)
    assert fit.loo_rmse_m == pytest.approx(0, abs=1e-9)
    assert [r.point_id for r in fit.residuals] == ["P0", "P1", "P2", "P3", "P4"]


def test_un_punto_movido_tiene_el_mayor_loo() -> None:
    points = _exact(SQUARE)
    moved = points[4]
    points[4] = PixelTarget(
        moved.point_id, moved.col, moved.row, (moved.target[0] + 5, moved.target[1])
    )
    fit = fit_affine_pairs(points, 4)
    loo = [r.loo_residual_m or 0.0 for r in fit.residuals]
    assert max(range(5), key=lambda k: loo[k]) == 4
    assert fit.max_residual_m == max(r.residual_m for r in fit.residuals)
    assert fit.rmse_m == pytest.approx(math.sqrt(sum(r.residual_m**2 for r in fit.residuals) / 5))


def test_colineales_repetidos_y_pocos_puntos_fallan() -> None:
    with pytest.raises(DegenerateAffineError, match="colineales o repetidos"):
        solve_affine(_exact([(0.0, 0.0), (1.0, 1.0), (2.0, 2.0)]))
    with pytest.raises(DegenerateAffineError, match="menos de 4 puntos retenidos: 3"):
        fit_affine_pairs(_exact(SQUARE[:3]), 4)
    with pytest.raises(DegenerateAffineError, match="puntos repetidos"):
        fit_affine_pairs(_exact([(0.0, 0.0), (0.0, 0.0), (1.0, 0.0), (1.0, 0.0)]), 4)
    with pytest.raises(DegenerateAffineError, match="colineales o repetidos"):
        solve_affine(_exact([(0.0, 0.0), (1.0, 0.0)]))


def test_loo_indeterminada_nombra_el_punto() -> None:
    # Sin P3 los otros tres son colineales.
    points = _exact([(0.0, 0.0), (1.0, 0.0), (2.0, 0.0), (0.0, 5.0)])
    with pytest.raises(DegenerateAffineError, match="LOO indeterminada sin P3"):
        fit_affine_pairs(points, 4)


def test_min_points_por_debajo_de_4_no_se_admite() -> None:
    with pytest.raises(ValueError, match="min_points"):
        fit_affine_pairs(_exact(SQUARE), 3)

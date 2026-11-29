"""Ajuste afín píxel → coordenadas por pares, sin `ControlPoint` (historia #308, ADR 0074).

Es el mismo cálculo de `georeferencing._solve`/`fit_affine` (mínimos cuadrados con
coordenadas centradas, `math.fsum`, la misma tolerancia de degeneración y los mismos
mensajes), copiado para no tocar `georeferencing.py` (riesgo R9 de #305: #221 lo toca). Lo
usan las hojas de renovación del Catastro, cuyos cruces de cuadrícula sí vienen del Catastro
y por eso no pueden ser `ControlPoint` (ADR 0043). Que `georeferencing` delegue aquí queda
para cuando #221 esté fusionada.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from parcel_intel.domain.georeferencing import AffineTransform, PointResidual

_DEGENERACY_TOLERANCE = 1e-12
MIN_POINTS_FLOOR = 4  # la LOO necesita 3 puntos sin el que se quita


class DegenerateAffineError(ValueError):
    """Los puntos no bastan para un ajuste afín (pocos, colineales, repetidos o con una LOO
    indeterminada). Mismos textos que `InsufficientControlPointsError`."""


@dataclass(frozen=True)
class PixelTarget:
    point_id: str
    col: float
    row: float
    target: tuple[float, float]


@dataclass(frozen=True)
class AffineFit:
    transform: AffineTransform
    n: int
    rmse_m: float
    max_residual_m: float
    loo_rmse_m: float
    residuals: tuple[PointResidual, ...]  # uno por punto, en el orden de entrada


def solve_affine(points: Sequence[PixelTarget]) -> AffineTransform:
    """Afín por mínimos cuadrados con ≥ 3 puntos no colineales; sin LOO."""
    n = len(points)
    if n < 3:
        raise DegenerateAffineError("puntos colineales o repetidos: no determinan una afín")
    mean_col = math.fsum(p.col for p in points) / n
    mean_row = math.fsum(p.row for p in points) / n
    mean_x = math.fsum(p.target[0] for p in points) / n
    mean_y = math.fsum(p.target[1] for p in points) / n
    us = [p.col - mean_col for p in points]
    vs = [p.row - mean_row for p in points]
    suu = math.fsum(u * u for u in us)
    svv = math.fsum(v * v for v in vs)
    suv = math.fsum(u * v for u, v in zip(us, vs, strict=True))
    det = suu * svv - suv * suv
    if suu == 0 or svv == 0 or det <= _DEGENERACY_TOLERANCE * suu * svv:
        raise DegenerateAffineError("puntos colineales o repetidos: no determinan una afín")

    def coefficients(values: list[float], mean: float) -> tuple[float, float, float]:
        shifted = [value - mean for value in values]
        su = math.fsum(u * s for u, s in zip(us, shifted, strict=True))
        sv = math.fsum(v * s for v, s in zip(vs, shifted, strict=True))
        b = (svv * su - suv * sv) / det
        c = (suu * sv - suv * su) / det
        return mean - b * mean_col - c * mean_row, b, c

    a, b, c = coefficients([p.target[0] for p in points], mean_x)
    d, e, f = coefficients([p.target[1] for p in points], mean_y)
    return AffineTransform(a, b, c, d, e, f)


def _residual(transform: AffineTransform, point: PixelTarget) -> float:
    x, y = transform.apply(point.col, point.row)
    return math.hypot(x - point.target[0], y - point.target[1])


def fit_affine_pairs(points: Sequence[PixelTarget], min_points: int) -> AffineFit:
    """Ajusta la afín con todos los puntos y mide su error (RMSE, máximo y LOO).

    `min_points` debe ser ≥ 4. Lanza `DegenerateAffineError` si hay menos de `min_points`,
    si son colineales o repetidos, o si quitar uno deja una afín indeterminada."""
    if min_points < MIN_POINTS_FLOOR:
        raise ValueError(f"min_points debe ser >= {MIN_POINTS_FLOOR}")
    if len(points) < min_points:
        raise DegenerateAffineError(f"menos de {min_points} puntos retenidos: {len(points)}")
    distinct = len({(p.col, p.row) for p in points})
    if distinct < 3:
        raise DegenerateAffineError(
            f"puntos repetidos: solo {distinct} posiciones distintas entre {len(points)}"
        )
    transform = solve_affine(points)
    loo: list[float] = []
    for index, point in enumerate(points):
        others = list(points[:index]) + list(points[index + 1 :])
        try:
            without = solve_affine(others)
        except DegenerateAffineError as error:
            raise DegenerateAffineError(
                f"LOO indeterminada sin {point.point_id}: {error}"
            ) from error
        loo.append(_residual(without, point))
    own = [_residual(transform, p) for p in points]
    residuals = tuple(
        PointResidual(point_id=p.point_id, residual_m=r, loo_residual_m=v)
        for p, r, v in zip(points, own, loo, strict=True)
    )
    return AffineFit(
        transform=transform,
        n=len(points),
        rmse_m=math.sqrt(math.fsum(r * r for r in own) / len(own)),
        max_residual_m=max(own),
        loo_rmse_m=math.sqrt(math.fsum(v * v for v in loo) / len(loo)),
        residuals=residuals,
    )

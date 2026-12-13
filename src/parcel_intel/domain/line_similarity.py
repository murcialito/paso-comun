"""Parecido entre dos multilíneas métricas (historia #804, ADR 0140).

La unión de tramos por casi igualdad necesita saber si dos recortes de un mismo tramo, uno
frente al Catastro y otro frente al IGN, son «el mismo» aunque no sean idénticos:

- `overlap_fraction(a, b)`: fracción de la longitud de `a` a <= `tolerance_m` de `b`, con la
  regla de muestreo de `candidate_evaluation.line_overlap_fraction` (ADR 0038): cada segmento se
  trocea en `ceil(L / step_m)` piezas iguales y cuenta el punto medio de cada pieza con peso
  igual a su longitud; aquí sobre todas las partes de `a`;
- `mutual_overlap(a, b)`: el menor de los dos solapes;
- `hausdorff_m(a, b)`: Hausdorff simétrico discreto, con los vértices de cada línea densificados
  a <= `step_m` y la distancia exacta punto-segmento a la otra.

Todo en EPSG:25830 (`ValueError` si no). Las partes de menos de 2 puntos se ignoran. Las
distancias se buscan en una rejilla de segmentos para no recorrer la otra línea entera por cada
punto; el resultado es el mismo que el de la búsqueda exhaustiva. Solo stdlib y `domain`.
"""

import math
from collections.abc import Iterator
from typing import Final

from parcel_intel.domain.geometry import MultiLineGeometry, Point

METRIC_SRID: Final = 25830
_CELL_M: Final = 25.0  # lado de la celda de la rejilla de segmentos

Segment = tuple[Point, Point]


def _check(a: MultiLineGeometry, b: MultiLineGeometry, step_m: float) -> None:
    if a.srid != METRIC_SRID or b.srid != METRIC_SRID:
        raise ValueError(f"las líneas deben estar en EPSG:{METRIC_SRID}: {a.srid}, {b.srid}")
    if not math.isfinite(step_m) or step_m <= 0:
        raise ValueError(f"step_m debe ser un número finito > 0: {step_m!r}")


def _segments(shape: MultiLineGeometry) -> list[Segment]:
    return [
        (p, q)
        for line in shape.lines
        if len(line) >= 2
        for p, q in zip(line, line[1:], strict=False)
    ]


def _point_segment_distance(p: Point, a: Point, b: Point) -> float:
    """La misma fórmula que `geometry.distance_point_to_shape` (proyección acotada a [0, 1])."""
    ax, ay = a
    bx, by = b
    px, py = p
    dx, dy = bx - ax, by - ay
    if dx == 0.0 and dy == 0.0:
        return math.hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


class _SegmentGrid:
    """Rejilla de celdas de `_CELL_M` con los segmentos de una línea que las cruzan (por la caja
    de cada trozo de <= `_CELL_M`). `within` y `nearest` dan lo mismo que recorrer todos los
    segmentos, mirando solo las celdas que pueden contener la respuesta."""

    def __init__(self, segments: list[Segment]) -> None:
        self._segments = segments
        self._cells: dict[tuple[int, int], list[int]] = {}
        for index, (a, b) in enumerate(segments):
            pieces = max(1, math.ceil(math.hypot(b[0] - a[0], b[1] - a[1]) / _CELL_M))
            seen: set[tuple[int, int]] = set()
            for k in range(pieces):
                t0, t1 = k / pieces, (k + 1) / pieces
                x0, y0 = a[0] + t0 * (b[0] - a[0]), a[1] + t0 * (b[1] - a[1])
                x1, y1 = a[0] + t1 * (b[0] - a[0]), a[1] + t1 * (b[1] - a[1])
                for i in range(self._cell(min(x0, x1)), self._cell(max(x0, x1)) + 1):
                    for j in range(self._cell(min(y0, y1)), self._cell(max(y0, y1)) + 1):
                        if (i, j) not in seen:
                            seen.add((i, j))
                            self._cells.setdefault((i, j), []).append(index)
        keys = self._cells.keys()
        self._extent = (
            (
                min(i for i, _ in keys),
                min(j for _, j in keys),
                max(i for i, _ in keys),
                max(j for _, j in keys),
            )
            if keys
            else (0, 0, -1, -1)
        )

    @staticmethod
    def _cell(value: float) -> int:
        return math.floor(value / _CELL_M)

    def _ring(self, ci: int, cj: int, k: int) -> Iterator[int]:
        """Índices de segmento de las celdas a distancia de Chebyshev exactamente `k`."""
        for i in range(ci - k, ci + k + 1):
            for j in range(cj - k, cj + k + 1):
                if max(abs(i - ci), abs(j - cj)) == k:
                    yield from self._cells.get((i, j), ())

    def within(self, p: Point, tolerance_m: float) -> bool:
        """¿Hay algún segmento a <= `tolerance_m` de `p`?"""
        segments = self._segments
        for i in range(self._cell(p[0] - tolerance_m), self._cell(p[0] + tolerance_m) + 1):
            for j in range(self._cell(p[1] - tolerance_m), self._cell(p[1] + tolerance_m) + 1):
                for index in self._cells.get((i, j), ()):
                    a, b = segments[index]
                    if _point_segment_distance(p, a, b) <= tolerance_m:
                        return True
        return False

    def nearest(self, p: Point) -> float:
        """Distancia mínima de `p` a los segmentos. Recorre anillos de celdas hasta que ninguna
        celda sin mirar puede estar más cerca que lo ya hallado."""
        if not self._segments:
            return math.inf
        ci, cj = self._cell(p[0]), self._cell(p[1])
        min_i, min_j, max_i, max_j = self._extent
        last = max(abs(ci - min_i), abs(ci - max_i), abs(cj - min_j), abs(cj - max_j))
        best = math.inf
        for k in range(last + 1):
            # Toda celda del anillo k está a > (k - 1) * _CELL_M de p.
            if (k - 1) * _CELL_M > best:
                break
            for index in self._ring(ci, cj, k):
                a, b = self._segments[index]
                distance = _point_segment_distance(p, a, b)
                if distance < best:
                    best = distance
        return best


def _bbox(segments: list[Segment]) -> tuple[float, float, float, float]:
    xs = [c[0] for s in segments for c in s]
    ys = [c[1] for s in segments for c in s]
    return (min(xs), min(ys), max(xs), max(ys))


def overlap_fraction(
    a: MultiLineGeometry, b: MultiLineGeometry, tolerance_m: float, step_m: float
) -> float:
    """Fracción de la longitud de `a` a <= `tolerance_m` de `b`: misma regla de muestreo que
    `candidate_evaluation.line_overlap_fraction` (ADR 0038: piezas de <= `step_m`, punto medio,
    peso = longitud), sobre todas las partes de `a`. 0.0 si `a` no tiene longitud o `b` no tiene
    ningún segmento."""
    _check(a, b, step_m)
    segments_a, segments_b = _segments(a), _segments(b)
    if not segments_a or not segments_b:
        return 0.0
    box_a, box_b = _bbox(segments_a), _bbox(segments_b)
    if (
        box_a[0] > box_b[2] + tolerance_m
        or box_b[0] > box_a[2] + tolerance_m
        or box_a[1] > box_b[3] + tolerance_m
        or box_b[1] > box_a[3] + tolerance_m
    ):
        return 0.0
    grid = _SegmentGrid(segments_b)
    covered: list[float] = []
    weights: list[float] = []
    for (ax, ay), (bx, by) in segments_a:
        length = math.hypot(bx - ax, by - ay)
        if length == 0:
            continue
        pieces = math.ceil(length / step_m)
        weight = length / pieces
        for i in range(pieces):
            t = (i + 0.5) / pieces
            weights.append(weight)
            if grid.within((ax + t * (bx - ax), ay + t * (by - ay)), tolerance_m):
                covered.append(weight)
    total = math.fsum(weights)
    if total == 0:
        return 0.0
    return math.fsum(covered) / total


def mutual_overlap(
    a: MultiLineGeometry, b: MultiLineGeometry, tolerance_m: float, step_m: float
) -> float:
    """min(overlap_fraction(a, b), overlap_fraction(b, a))."""
    return min(
        overlap_fraction(a, b, tolerance_m, step_m), overlap_fraction(b, a, tolerance_m, step_m)
    )


def _densified(segments: list[Segment], step_m: float) -> Iterator[Point]:
    """Vértices de los segmentos y puntos intermedios a <= `step_m` entre ellos."""
    for (ax, ay), (bx, by) in segments:
        pieces = max(1, math.ceil(math.hypot(bx - ax, by - ay) / step_m))
        for i in range(pieces + 1):
            t = i / pieces
            yield (ax + t * (bx - ax), ay + t * (by - ay))


def _directed(points: list[Segment], other: list[Segment], step_m: float) -> float:
    grid = _SegmentGrid(other)
    return max(grid.nearest(p) for p in _densified(points, step_m))


def hausdorff_m(a: MultiLineGeometry, b: MultiLineGeometry, step_m: float) -> float:
    """Hausdorff simétrico discreto: vértices de cada línea densificados a <= `step_m`, distancia
    exacta punto-segmento a la otra. `math.inf` si alguna no tiene ningún segmento."""
    _check(a, b, step_m)
    segments_a, segments_b = _segments(a), _segments(b)
    if not segments_a or not segments_b:
        return math.inf
    return max(_directed(segments_a, segments_b, step_m), _directed(segments_b, segments_a, step_m))

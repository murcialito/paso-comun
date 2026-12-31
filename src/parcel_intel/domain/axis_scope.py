"""Qué km del eje publicado de una vía quedan fuera de la zona analizada (historia #1156).

La zona analizada es la unión de los términos municipales del ámbito (los mismos que dan
`parte_en_ambito`). Sobre cada línea publicada (`PublishedAxisLine`, ya simplificada a 5 m) se
buscan los cruces de cada segmento con los bordes de esos términos y se decide dentro o fuera
por el punto medio de cada trozo entre cruces. El km de un cruce se interpola entre los km de
los dos vértices del segmento. Los trozos de fuera, o los huecos de dentro entre dos de fuera,
de menos de `OUT_OF_SCOPE_MIN_M` se absorben: no se pintan astillas en la cinta.

Puro y determinista: solo stdlib y `domain`.
"""

import math
from collections import defaultdict
from collections.abc import Sequence

from parcel_intel.domain.geometry import Point, Ring, point_in_ring
from parcel_intel.domain.published_axis import PublishedAxisLine

OUT_OF_SCOPE_MIN_M = 50.0
"""Por debajo, un trozo de fuera (o de dentro entre dos de fuera) se absorbe."""

_CELL_M = 500.0

Interval = tuple[float, float]


class ScopeIndex:
    """Bordes de los términos en una rejilla, para no recorrer todos en cada segmento."""

    def __init__(self, rings: Sequence[Ring]) -> None:
        self.rings = tuple(rings)
        self.bboxes = tuple(
            (min(x for x, _ in r), min(y for _, y in r), max(x for x, _ in r), max(y for _, y in r))
            for r in self.rings
        )
        self.cells: dict[tuple[int, int], list[tuple[Point, Point]]] = defaultdict(list)
        for ring in self.rings:
            for i, a in enumerate(ring):
                b = ring[(i + 1) % len(ring)]
                if a == b:
                    continue
                for cell in _cells(a, b):
                    self.cells[cell].append((a, b))

    def crossings(self, p: Point, q: Point) -> list[float]:
        found: set[float] = set()
        seen: set[tuple[Point, Point]] = set()
        for cell in _cells(p, q):
            for edge in self.cells.get(cell, ()):
                if edge in seen:
                    continue
                seen.add(edge)
                t = _segment_param(p, q, edge[0], edge[1])
                if t is not None:
                    found.add(t)
        return sorted(found)

    def inside(self, point: Point) -> bool:
        x, y = point
        return any(
            b[0] <= x <= b[2] and b[1] <= y <= b[3] and point_in_ring(point, ring)
            for ring, b in zip(self.rings, self.bboxes, strict=True)
        )


def _cells(a: Point, b: Point) -> list[tuple[int, int]]:
    x0, x1 = sorted((a[0], b[0]))
    y0, y1 = sorted((a[1], b[1]))
    return [
        (i, j)
        for i in range(math.floor(x0 / _CELL_M), math.floor(x1 / _CELL_M) + 1)
        for j in range(math.floor(y0 / _CELL_M), math.floor(y1 / _CELL_M) + 1)
    ]


def _segment_param(p: Point, q: Point, a: Point, b: Point) -> float | None:
    """Parámetro `t` en [0, 1] de `p→q` donde corta a `a→b`, o `None` (paralelos o sin corte)."""
    rx, ry = q[0] - p[0], q[1] - p[1]
    sx, sy = b[0] - a[0], b[1] - a[1]
    denom = rx * sy - ry * sx
    if denom == 0:
        return None
    qx, qy = a[0] - p[0], a[1] - p[1]
    t = (qx * sy - qy * sx) / denom
    u = (qx * ry - qy * rx) / denom
    if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0:
        return t
    return None


def _merge(intervals: list[Interval], min_m: float) -> list[Interval]:
    merged: list[Interval] = []
    for a, b in intervals:
        if merged and a - merged[-1][1] < min_m:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return [(a, b) for a, b in merged if b - a >= min_m]


def out_of_scope_intervals(
    line: PublishedAxisLine, rings: Sequence[Ring], min_m: float = OUT_OF_SCOPE_MIN_M
) -> tuple[Interval, ...]:
    """Intervalos de km (en metros, 1 decimal) de `line` fuera de la unión de `rings`."""
    return _out_of_scope(line, ScopeIndex(rings), min_m)


def _out_of_scope(
    line: PublishedAxisLine, index: ScopeIndex, min_m: float
) -> tuple[Interval, ...]:
    outside: list[Interval] = []
    for (p, q), (ka, kb) in zip(
        zip(line.points, line.points[1:], strict=False),
        zip(line.km_m, line.km_m[1:], strict=False),
        strict=True,
    ):
        cuts = [0.0, *(t for t in index.crossings(p, q) if 0.0 < t < 1.0), 1.0]
        for t0, t1 in zip(cuts, cuts[1:], strict=False):
            tm = (t0 + t1) / 2
            mid = (p[0] + (q[0] - p[0]) * tm, p[1] + (q[1] - p[1]) * tm)
            if not index.inside(mid):
                a, b = ka + (kb - ka) * t0, ka + (kb - ka) * t1
                if outside and math.isclose(outside[-1][1], a, abs_tol=1e-6):
                    outside[-1] = (outside[-1][0], b)
                else:
                    outside.append((a, b))
    return tuple((round(a, 1) + 0.0, round(b, 1) + 0.0) for a, b in _merge(outside, min_m))


def axes_out_of_scope(
    lines: Sequence[PublishedAxisLine], index: ScopeIndex, min_m: float = OUT_OF_SCOPE_MIN_M
) -> tuple[tuple[int, tuple[Interval, ...]], ...]:
    """`(número de eje, intervalos fuera)` de cada línea, con un índice ya hecho de los términos."""
    return tuple((line.number, _out_of_scope(line, index, min_m)) for line in lines)

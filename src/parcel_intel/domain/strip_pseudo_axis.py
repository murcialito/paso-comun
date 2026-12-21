"""Recorrido de piezas del pseudo-eje de una franja, con holgura al borde opuesto (historia
#846, ADR 0147). Solo stdlib.

Una franja (`Geometry`) se recorre anillo a anillo y arista a arista; cada arista se trocea en
`ceil(L / SAMPLE_STEP_M)` piezas iguales (ADR 0025 §2). Cada pieza tiene tres puntos **sobre
el borde** (extremos y punto medio) y la normal interior `ν` de su arista. El pseudo-eje
desplaza cada uno de esos puntos por `ν`:

- la semianchura media del anillo `h = |área| / perímetro` (el pseudo-eje de antes), si la
  sección por ese punto (rayo por `ν` hasta el primer borde del sujeto, salvo la arista de
  origen) mide al menos `h + STRIP_AXIS_CLEARANCE_M` o no tiene corte;
- si no, `min(h, max(t / 2, t − STRIP_AXIS_CLEARANCE_M))`, con `t` la sección: el punto queda
  dentro de la franja, a la holgura del borde opuesto (o en mitad de la sección si es más
  estrecha que dos holguras).

Un extremo de pieza que cae en un vértice **agudo** (el rayo sale del polígono nada más
empezar, porque la arista vecina forma menos de 90° con la de la pieza) no tiene sección:
se desplaza `h` si ese punto queda dentro del sujeto o a no más de la holgura de su borde y,
si no, se queda sobre el borde (desplazamiento 0). Es la regla que hace falta en las puntas:
sin ella el extremo saldría `h` fuera de la franja.

Donde ningún punto se mueve, las coordenadas salen bit a bit iguales a las del pseudo-eje
anterior (mismas operaciones y en el mismo orden). Lo usan `trail_samples` (las muestras) y
`strip_cover` (las secciones del punto medio, que no dependen del eje).
"""

import math
from dataclasses import dataclass
from functools import lru_cache

from parcel_intel.domain.discrepancy_criterion import (
    SAMPLE_STEP_M,
    STRIP_AXIS_CLEARANCE_M,
    STRIP_SECTION_MAX_M,
)
from parcel_intel.domain.geometry import (
    BBox,
    Geometry,
    Point,
    distance_point_to_shape,
    ring_perimeter,
    ring_signed_area,
)
from parcel_intel.domain.spatial_index import GridIndex

_RAY_EPSILON = 1e-6  # un corte con t <= esto es el propio borde de origen
_PARALLEL_EPSILON = 1e-12
_INDEX_CELL_M = 100.0

EdgeIndex = GridIndex[tuple[tuple[int, int], Point, Point]]


@dataclass(frozen=True)
class AxisPiece:
    """Una pieza del pseudo-eje de una franja: el `TrailSample` de `trail_samples` y la
    `StripSection` de `strip_cover` salen de aquí."""

    part: int  # índice de anillo (el `part` de TrailSample)
    edge: tuple[int, int]  # (anillo, arista) de origen, que el rayo no corta
    border_start: Point  # extremos y punto medio de la pieza SOBRE el borde
    border_mid: Point
    border_end: Point
    edge_direction: Point  # u unitario
    normal: Point  # ν normal interior unitaria
    edge_length_m: float  # |arista|
    pieces_in_edge: int  # n = ceil(|arista| / SAMPLE_STEP_M)
    half_width_m: float  # h = |área| / perímetro del anillo
    # Primer corte del rayo desde border_mid si es <= max(STRIP_SECTION_MAX_M, h + holgura).
    mid_section_m: float | None
    start_offset_m: float  # desplazamiento de cada punto por ν (`axis_offset_m`)
    mid_offset_m: float
    end_offset_m: float

    @property
    def piece_length_m(self) -> float:
        return self.edge_length_m / self.pieces_in_edge

    @property
    def moved(self) -> bool:
        """Algún punto se desplaza otra cosa que `h` (el pseudo-eje anterior)."""
        h = self.half_width_m
        return self.start_offset_m != h or self.mid_offset_m != h or self.end_offset_m != h


def axis_offset_m(half_width_m: float, local_width_m: float | None) -> float:
    """`h` (el MISMO float) si no hay corte o si `local_width_m >= h + STRIP_AXIS_CLEARANCE_M`;
    si no, `min(h, max(t / 2, t − STRIP_AXIS_CLEARANCE_M))`."""
    if local_width_m is None or local_width_m >= half_width_m + STRIP_AXIS_CLEARANCE_M:
        return half_width_m
    t = local_width_m
    return min(half_width_m, max(t / 2.0, t - STRIP_AXIS_CLEARANCE_M))


def edge_index(shape: Geometry) -> EdgeIndex:
    """Índice de las aristas de longitud no nula de todos los anillos del sujeto."""
    items: list[tuple[BBox, tuple[tuple[int, int], Point, Point]]] = []
    for ring_index, ring in enumerate(shape.rings):
        if len(ring) < 2:
            continue
        for edge, (a, b) in enumerate(zip(ring, (*ring[1:], ring[0]), strict=False)):
            if a == b:
                continue
            box = (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))
            items.append((box, ((ring_index, edge), a, b)))
    return GridIndex.build(items, _INDEX_CELL_M)


def _cross(a: Point, b: Point) -> float:
    return a[0] * b[1] - a[1] * b[0]


def first_exit(
    origin: Point,
    normal: Point,
    origin_edge: tuple[int, int],
    edges: EdgeIndex,
    max_length_m: float,
) -> float | None:
    """Menor `t > ε` en que el rayo `origin + t·ν` corta una arista del sujeto distinta de
    `origin_edge`, si es `<= max_length_m`; si no, `None`. Las aristas paralelas al rayo no
    cortan."""
    px, py = origin
    nu = normal
    far = (px + nu[0] * max_length_m, py + nu[1] * max_length_m)
    box = (min(px, far[0]), min(py, far[1]), max(px, far[0]), max(py, far[1]))
    best: float | None = None
    for edge_id, c, d in edges.query(box):
        if edge_id == origin_edge:
            continue
        e = (d[0] - c[0], d[1] - c[1])
        denominator = _cross(nu, e)
        if abs(denominator) <= _PARALLEL_EPSILON:
            continue  # paralela o colineal con el rayo: no es un corte
        w = (c[0] - px, c[1] - py)
        t = _cross(w, e) / denominator
        s = _cross(w, nu) / denominator
        if t <= _RAY_EPSILON or t > max_length_m or s < 0.0 or s > 1.0:
            continue
        if best is None or t < best:
            best = t
    return best


def _lerp(a: Point, b: Point, t: float) -> Point:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def _neighbour(ring: tuple[Point, ...], index: int, step: int) -> Point | None:
    """Primer vértice distinto de `ring[index]` andando `step` (±1) por el anillo."""
    vertex = ring[index]
    size = len(ring)
    for k in range(1, size):
        other = ring[(index + step * k) % size]
        if other != vertex:
            return other
    return None


def _acute_vertex(vertex: Point, along: Point, normal: Point, neighbour: Point | None) -> bool:
    """¿Sale del polígono el rayo por `ν` desde `vertex`? Sí si la arista vecina va hacia el
    mismo lado que la pieza (`along`, unitario hacia dentro de la arista) y hacia el interior:
    el ángulo interior en el vértice es menor de 90°."""
    if neighbour is None:
        return False
    w = (neighbour[0] - vertex[0], neighbour[1] - vertex[1])
    return w[0] * along[0] + w[1] * along[1] > 0.0 and w[0] * normal[0] + w[1] * normal[1] >= 0.0


def _vertex_offset(shape: Geometry, vertex: Point, normal: Point, half_width: float) -> float:
    """Desplazamiento en un vértice agudo: `h` si `vertex + h·ν` queda dentro del sujeto o a
    no más de `STRIP_AXIS_CLEARANCE_M` de su borde; si no, 0 (el punto se queda en el borde)."""
    candidate = shifted(vertex, normal, half_width)
    if distance_point_to_shape(candidate, shape) <= STRIP_AXIS_CLEARANCE_M:
        return half_width
    return 0.0


@lru_cache(maxsize=1024)
def strip_axis_pieces(shape: Geometry) -> tuple[AxisPiece, ...]:
    """Piezas de la franja, en el orden de siempre: mismos anillos descartados (< 3 puntos o
    área 0), mismas aristas descartadas (longitud 0) y mismo troceo `ceil(L / SAMPLE_STEP_M)`
    que el pseudo-eje anterior."""
    edges = edge_index(shape)
    pieces: list[AxisPiece] = []
    for part, ring in enumerate(shape.rings):
        if len(ring) < 3:
            continue
        area = ring_signed_area(ring)
        if area == 0.0:
            continue
        half_width = abs(area) / ring_perimeter(ring)
        counter_clockwise = area > 0.0
        end_reach = half_width + STRIP_AXIS_CLEARANCE_M
        mid_reach = max(STRIP_SECTION_MAX_M, end_reach)
        for edge, (a, b) in enumerate(zip(ring, (*ring[1:], ring[0]), strict=False)):
            dx, dy = b[0] - a[0], b[1] - a[1]
            length = math.hypot(dx, dy)
            if length <= 0.0:
                continue
            ux, uy = dx / length, dy / length
            # Normal interior: izquierda si antihorario, derecha si horario.
            normal = (
                (-dy / length, dx / length) if counter_clockwise else (dy / length, -dx / length)
            )
            n = math.ceil(length / SAMPLE_STEP_M)
            origin = (part, edge)

            # Puntos de división sobre el borde (k / n), con los mismos cálculos de siempre.
            division: list[Point] = [_lerp(a, b, k / n) for k in range(n)]
            division.append(b)
            offsets: list[float] = []
            for k, point in enumerate(division):
                vertex = edge if k == 0 else ((edge + 1) % len(ring) if k == n else None)
                acute = vertex is not None and _acute_vertex(
                    point,
                    (ux, uy) if k == 0 else (-ux, -uy),
                    normal,
                    _neighbour(ring, vertex, -1 if k == 0 else 1),
                )
                offsets.append(
                    _vertex_offset(shape, point, normal, half_width)
                    if acute
                    else axis_offset_m(
                        half_width, first_exit(point, normal, origin, edges, end_reach)
                    )
                )
            for k in range(n):
                mid = _lerp(a, b, (k + 0.5) / n)
                section = first_exit(mid, normal, origin, edges, mid_reach)
                pieces.append(
                    AxisPiece(
                        part=part,
                        edge=origin,
                        border_start=division[k],
                        border_mid=mid,
                        border_end=division[k + 1],
                        edge_direction=(ux, uy),
                        normal=normal,
                        edge_length_m=length,
                        pieces_in_edge=n,
                        half_width_m=half_width,
                        mid_section_m=section,
                        start_offset_m=offsets[k],
                        mid_offset_m=axis_offset_m(half_width, section),
                        end_offset_m=offsets[k + 1],
                    )
                )
    return tuple(pieces)


def shifted(point: Point, normal: Point, offset_m: float) -> Point:
    """`point + offset·ν`, con las mismas operaciones que el pseudo-eje anterior."""
    ox, oy = normal[0] * offset_m, normal[1] * offset_m
    return (point[0] + ox, point[1] + oy)

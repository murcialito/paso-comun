"""Dirección de paso de un polígono junto a un punto (historia #1074, ADR 0178). Solo stdlib.

La regla del ángulo del criterio `discrepancia_trazados@5` (ADR 0177) compara la dirección del
eje de una vía pecuaria con la de la contraparte que la cubre. El borde más cercano de un polígono
no es una dirección de paso (puede ser un remate o una arista corta y oblicua de una punta), así
que con un polígono la dirección se mide en una ventana: las aristas de todos los anillos
recortadas a un disco de radio `COVER_POLYGON_DIRECTION_RADIUS_M` centrado en el punto del borde
más cercano, sumadas como tensor de orientación (ángulo doble, ponderado por la longitud
recortada). Los dos lados largos dominan sobre el remate, que mide una anchura.

Es determinista: el ángulo doble no distingue sentido y la suma es sobre todas las aristas, así
que no depende del sentido de los anillos ni del vértice de partida.
"""

import math
from functools import lru_cache

from parcel_intel.domain.discrepancy_criterion import (
    COVER_POLYGON_DIRECTION_MIN_COHERENCE,
    COVER_POLYGON_DIRECTION_RADIUS_M,
)
from parcel_intel.domain.geometry import Geometry, Point, nearest_segment
from parcel_intel.domain.strip_pseudo_axis import EdgeIndex, edge_index

_edges = lru_cache(maxsize=1024)(edge_index)


def _closest_on_segment(p: Point, a: Point, b: Point) -> Point:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    if length2 == 0.0:
        return a
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2
    t = max(0.0, min(1.0, t))
    return (a[0] + t * dx, a[1] + t * dy)


def _length_in_disc(a: Point, b: Point, centre: Point, radius: float) -> float:
    """Longitud del segmento `ab` dentro del disco (corte segmento-círculo)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    fx, fy = a[0] - centre[0], a[1] - centre[1]
    qa = dx * dx + dy * dy
    if qa == 0.0:
        return 0.0
    qb = 2.0 * (fx * dx + fy * dy)
    qc = fx * fx + fy * fy - radius * radius
    disc = qb * qb - 4.0 * qa * qc
    if disc <= 0.0:
        return 0.0
    root = math.sqrt(disc)
    t1 = max(0.0, (-qb - root) / (2.0 * qa))
    t2 = min(1.0, (-qb + root) / (2.0 * qa))
    if t2 <= t1:
        return 0.0
    return (t2 - t1) * math.sqrt(qa)


def _window_direction(edges: EdgeIndex, centre: Point, radius: float) -> Point | None:
    window = (centre[0] - radius, centre[1] - radius, centre[0] + radius, centre[1] + radius)
    c = s = total = 0.0
    for _, a, b in edges.query(window):
        w = _length_in_disc(a, b, centre, radius)
        if w <= 0.0:
            continue
        theta = math.atan2(b[1] - a[1], b[0] - a[0])
        c += w * math.cos(2.0 * theta)
        s += w * math.sin(2.0 * theta)
        total += w
    if total == 0.0 or math.hypot(c, s) < COVER_POLYGON_DIRECTION_MIN_COHERENCE * total:
        return None
    angle = 0.5 * math.atan2(s, c)
    return (math.cos(angle), math.sin(angle))


def polygon_pass_direction(point: Point, shape: Geometry) -> Point | None:
    """Dirección de paso (vector unitario; como recta, sin sentido) de `shape` junto a `point`.

    1. `q` = punto del borde de `shape` más cercano a `point` (`nearest_segment`: el primero en
       el orden de los anillos si hay empate). Vale también con `point` dentro (distancia 0).
    2. Para cada arista de longitud > 0 de todos los anillos, `w` = su longitud dentro del disco
       de radio `COVER_POLYGON_DIRECTION_RADIUS_M` centrado en `q`, y `θ` su rumbo.
    3. Tensor de orientación (ángulo doble): `C = Σ w·cos 2θ`, `S = Σ w·sin 2θ`, `W = Σ w`.
    4. Si `W == 0` o `hypot(C, S) < COVER_POLYGON_DIRECTION_MIN_COHERENCE · W`, None (sin
       dirección: cruce de caminos, esquina en L, plaza). Si no, `θ* = ½·atan2(S, C)` y se
       devuelve `(cos θ*, sin θ*)`.
    """
    segment = nearest_segment(point, shape)
    if segment is None:
        return None
    q = _closest_on_segment(point, segment[0], segment[1])
    return _window_direction(_edges(shape), q, COVER_POLYGON_DIRECTION_RADIUS_M)

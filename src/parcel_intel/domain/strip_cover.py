"""Cubrimiento por franja: ¿recorre una contraparte la franja sujeto por dentro? (historia
#542, ADR 0102). Solo stdlib.

Por cada muestra del pseudo-eje de una franja (`trail_samples`, ADR 0025) se calcula su
**sección transversal**: desde el punto medio de su pieza **sobre el borde**, por la normal
interior, hasta el primer borde del sujeto (cualquier anillo salvo la arista de origen; las
aristas paralelas al rayo no cortan). Si la sección pasa de `STRIP_SECTION_MAX_M`, la muestra
no tiene sección y no se puede cubrir por franja.

Una muestra **toca** si un segmento de alguna contraparte corta la sección alargada el margen
por los dos extremos; el toque es **alineado** si además ese segmento forma como mucho
`STRIP_COVER_MAX_ANGLE_DEG` con la arista de la muestra. Una **racha** es una secuencia cíclica
máxima (por anillo) de muestras que tocan; una muestra sin sección la corta. Una muestra está
**cubierta por franja** si toca y su racha suma al menos `STRIP_COVER_MIN_ALIGNED_M` de piezas
con toque alineado.

Este módulo no importa `discrepancy.py` (es al revés): recorre las piezas igual que
`trail_samples`, y `tests/domain/test_strip_cover.py` comprueba que las dos dan las mismas
muestras (mismo número, orden y parte, y `border + h·ν == sample.point`).
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from parcel_intel.domain.discrepancy_criterion import (
    SAMPLE_STEP_M,
    STRIP_COVER_MAX_ANGLE_DEG,
    STRIP_COVER_MIN_ALIGNED_M,
    STRIP_SECTION_MAX_M,
)
from parcel_intel.domain.geometry import (
    BBox,
    Geometry,
    Point,
    TrailShape,
    ring_signed_area,
    segments_intersect,
    shape_segments,
)
from parcel_intel.domain.spatial_index import GridIndex

_RAY_EPSILON = 1e-6  # un corte con t <= esto es el propio borde de origen
_PARALLEL_EPSILON = 1e-12
_INDEX_CELL_M = 100.0


@dataclass(frozen=True)
class StripSection:
    border: Point  # p: punto medio de la pieza, sobre el borde (sin desplazar)
    exit: Point  # p + t·ν: primer borde opuesto
    edge_direction: Point  # u: dirección unitaria de la arista
    normal: Point  # ν: normal interior unitaria (la de `trail_samples`)
    piece_length_m: float  # |arista| / n: longitud real de la pieza

    @property
    def width_m(self) -> float:
        return math.hypot(self.exit[0] - self.border[0], self.exit[1] - self.border[1])


@dataclass(frozen=True)
class _Piece:
    border: Point
    edge_direction: Point
    normal: Point
    piece_length_m: float
    part: int
    edge: tuple[int, int]  # (anillo, arista): la de origen, que el rayo no corta


def _pieces(shape: Geometry) -> list[_Piece]:
    """Piezas de la franja en el orden de `trail_samples`: mismos anillos descartados
    (< 3 puntos o área 0), mismas aristas descartadas (longitud 0), mismo troceo."""
    pieces: list[_Piece] = []
    for part, ring in enumerate(shape.rings):
        if len(ring) < 3:
            continue
        area = ring_signed_area(ring)
        if area == 0.0:
            continue
        counter_clockwise = area > 0.0
        for edge, (a, b) in enumerate(zip(ring, (*ring[1:], ring[0]), strict=False)):
            dx, dy = b[0] - a[0], b[1] - a[1]
            length = math.hypot(dx, dy)
            if length <= 0.0:
                continue
            ux, uy = dx / length, dy / length
            normal = (-uy, ux) if counter_clockwise else (uy, -ux)
            n = math.ceil(length / SAMPLE_STEP_M)
            for k in range(n):
                t = (k + 0.5) / n
                pieces.append(
                    _Piece(
                        border=(a[0] + dx * t, a[1] + dy * t),
                        edge_direction=(ux, uy),
                        normal=normal,
                        piece_length_m=length / n,
                        part=part,
                        edge=(part, edge),
                    )
                )
    return pieces


def _edge_index(shape: Geometry) -> GridIndex[tuple[tuple[int, int], Point, Point]]:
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


def _first_exit(
    piece: _Piece, edges: GridIndex[tuple[tuple[int, int], Point, Point]]
) -> float | None:
    """Menor `t > ε` en que el rayo `border + t·ν` corta una arista del sujeto, si es
    `<= STRIP_SECTION_MAX_M`; si no, `None`."""
    px, py = piece.border
    nu = piece.normal
    far = (px + nu[0] * STRIP_SECTION_MAX_M, py + nu[1] * STRIP_SECTION_MAX_M)
    box = (min(px, far[0]), min(py, far[1]), max(px, far[0]), max(py, far[1]))
    best: float | None = None
    for edge_id, c, d in edges.query(box):
        if edge_id == piece.edge:
            continue
        e = (d[0] - c[0], d[1] - c[1])
        denominator = _cross(nu, e)
        if abs(denominator) <= _PARALLEL_EPSILON:
            continue  # paralela o colineal con el rayo: no es un corte
        w = (c[0] - px, c[1] - py)
        t = _cross(w, e) / denominator
        s = _cross(w, nu) / denominator
        if t <= _RAY_EPSILON or t > STRIP_SECTION_MAX_M or s < 0.0 or s > 1.0:
            continue
        if best is None or t < best:
            best = t
    return best


def strip_sections(shape: Geometry) -> tuple[StripSection | None, ...]:
    """Una por muestra de `trail_samples(shape)`, en el mismo orden; `None` si la muestra
    no tiene sección (el primer borde opuesto queda a más de `STRIP_SECTION_MAX_M`)."""
    edges = _edge_index(shape)
    sections: list[StripSection | None] = []
    for piece in _pieces(shape):
        t = _first_exit(piece, edges)
        if t is None:
            sections.append(None)
            continue
        px, py = piece.border
        sections.append(
            StripSection(
                border=piece.border,
                exit=(px + piece.normal[0] * t, py + piece.normal[1] * t),
                edge_direction=piece.edge_direction,
                normal=piece.normal,
                piece_length_m=piece.piece_length_m,
            )
        )
    return tuple(sections)


def strip_parts(shape: Geometry) -> tuple[int, ...]:
    """Anillo de cada muestra de `trail_samples(shape)` (para las rachas cíclicas)."""
    return tuple(piece.part for piece in _pieces(shape))


@dataclass(frozen=True)
class StripCover:
    covered: tuple[bool, ...]  # por muestra: cubierta por franja
    counterpart_indices: frozenset[int]  # contrapartes que tocan alguna muestra cubierta


def _touches(
    section: StripSection,
    margin_m: float,
    segments: GridIndex[tuple[int, Point, Point]],
) -> tuple[set[int], bool]:
    """(contrapartes que tocan la sección alargada, ¿alguna con toque alineado?)."""
    nx, ny = section.normal
    start = (section.border[0] - nx * margin_m, section.border[1] - ny * margin_m)
    end = (section.exit[0] + nx * margin_m, section.exit[1] + ny * margin_m)
    box = (
        min(start[0], end[0]),
        min(start[1], end[1]),
        max(start[0], end[0]),
        max(start[1], end[1]),
    )
    min_cos = math.cos(math.radians(STRIP_COVER_MAX_ANGLE_DEG))
    touching: set[int] = set()
    aligned = False
    for index, a, b in segments.query(box):
        if not segments_intersect(start, end, a, b):
            continue
        touching.add(index)
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        cosine = abs(
            (b[0] - a[0]) * section.edge_direction[0] + (b[1] - a[1]) * section.edge_direction[1]
        )
        if cosine >= min_cos * length:
            aligned = True
    return touching, aligned


def _runs(indices: list[int], touches: Sequence[bool]) -> list[list[int]]:
    """Rachas cíclicas máximas de muestras que tocan, dentro de un anillo."""
    if not indices:
        return []
    if all(touches[i] for i in indices):
        return [list(indices)]
    first_gap = next(k for k, i in enumerate(indices) if not touches[i])
    rotated = indices[first_gap:] + indices[:first_gap]
    runs: list[list[int]] = []
    current: list[int] = []
    for i in rotated:
        if touches[i]:
            current.append(i)
        elif current:
            runs.append(current)
            current = []
    if current:
        runs.append(current)
    return runs


def strip_cover(
    sections: Sequence[StripSection | None],
    parts: Sequence[int],
    counterparts: Sequence[tuple[int, TrailShape]],
    margin_m: float,
) -> StripCover:
    """Muestras cubiertas por franja (ver el módulo). `counterparts` = (índice del llamante,
    forma); los segmentos de longitud 0 no cuentan. Determinista: no depende del orden de
    `counterparts` salvo por los índices que devuelve."""
    if len(sections) != len(parts):
        raise ValueError("strip_cover: secciones y partes de distinta longitud")
    items: list[tuple[BBox, tuple[int, Point, Point]]] = []
    for index, shape in counterparts:
        for a, b in shape_segments(shape):
            if a == b:
                continue
            box = (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))
            items.append((box, (index, a, b)))
    segments = GridIndex.build(items, _INDEX_CELL_M)

    touches: list[bool] = []
    aligned: list[bool] = []
    touching: list[set[int]] = []
    for section in sections:
        if section is None or not items:
            touches.append(False)
            aligned.append(False)
            touching.append(set())
            continue
        found, is_aligned = _touches(section, margin_m, segments)
        touches.append(bool(found))
        aligned.append(is_aligned)
        touching.append(found)

    by_part: dict[int, list[int]] = {}
    for i, part in enumerate(parts):
        by_part.setdefault(part, []).append(i)

    covered = [False] * len(sections)
    implicated: set[int] = set()
    for part in sorted(by_part):
        for run in _runs(by_part[part], touches):
            aligned_length = math.fsum(
                section.piece_length_m
                for i in run
                if aligned[i] and (section := sections[i]) is not None
            )
            if aligned_length >= STRIP_COVER_MIN_ALIGNED_M:
                for i in run:
                    covered[i] = True
                    implicated.update(touching[i])
    return StripCover(covered=tuple(covered), counterpart_indices=frozenset(implicated))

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

Este módulo no importa `discrepancy.py` (es al revés). Desde la historia #846 (ADR 0147) el
espejo con `trail_samples` es estructural: los dos se construyen desde el mismo recorrido de
piezas (`strip_pseudo_axis.strip_axis_pieces`), y `tests/domain/test_strip_cover.py` lo comprueba
(mismo número, orden y parte, y `border + mid_offset_m·ν == sample.point`). Las secciones no
dependen del pseudo-eje: salen las mismas que antes.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from parcel_intel.domain.discrepancy_criterion import (
    STRIP_COVER_MAX_ANGLE_DEG,
    STRIP_COVER_MIN_ALIGNED_M,
    STRIP_SECTION_MAX_M,
)
from parcel_intel.domain.geometry import (
    BBox,
    Geometry,
    Point,
    TrailShape,
    segments_intersect,
    shape_segments,
)
from parcel_intel.domain.spatial_index import GridIndex
from parcel_intel.domain.strip_pseudo_axis import AxisPiece, strip_axis_pieces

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


def strip_sections_of(pieces: Sequence[AxisPiece]) -> tuple[StripSection | None, ...]:
    """Sección de cada pieza de `strip_axis_pieces`; `None` si el primer borde opuesto queda a
    más de `STRIP_SECTION_MAX_M`."""
    sections: list[StripSection | None] = []
    for piece in pieces:
        t = piece.mid_section_m
        if t is None or t > STRIP_SECTION_MAX_M:
            sections.append(None)
            continue
        px, py = piece.border_mid
        sections.append(
            StripSection(
                border=piece.border_mid,
                exit=(px + piece.normal[0] * t, py + piece.normal[1] * t),
                edge_direction=piece.edge_direction,
                normal=piece.normal,
                piece_length_m=piece.piece_length_m,
            )
        )
    return tuple(sections)


def strip_sections(shape: Geometry) -> tuple[StripSection | None, ...]:
    """Una por muestra de `trail_samples(shape)`, en el mismo orden; `None` si la muestra
    no tiene sección (el primer borde opuesto queda a más de `STRIP_SECTION_MAX_M`)."""
    return strip_sections_of(strip_axis_pieces(shape))


def strip_parts(shape: Geometry) -> tuple[int, ...]:
    """Anillo de cada muestra de `trail_samples(shape)` (para las rachas cíclicas)."""
    return tuple(piece.part for piece in strip_axis_pieces(shape))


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

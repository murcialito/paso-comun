"""Tramos continuos y ordenados de un indicio sobre el eje de su vía (historia #458, ADR 0089).

Cada trozo del indicio (`indicio_pieces`, #414) se trocea en piezas de `STRETCH_STEP_M`; cada
pieza se proyecta sobre el eje de la vía (`strip_axis`) y aporta un intervalo de km. Los
intervalos del indicio se unen y se funden con huecos de hasta `STRETCH_MERGE_GAP_M`: los dos
bordes de una franja y el anillo del pseudo-eje caen sobre el mismo intervalo y se unifican
solos. Una tabla lleva cada trozo (record_id, k) a su tramo.

Puro y determinista: solo stdlib y `domain`. Sin red, sin LLM.
"""

import bisect
import hashlib
import math
import re
from dataclasses import dataclass
from typing import Literal

from parcel_intel.domain.discrepancy import DiscrepancyKind
from parcel_intel.domain.discrepancy_criterion import SourceKind
from parcel_intel.domain.geometry import BBox, Line, Point
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.spatial_index import GridIndex
from parcel_intel.domain.strip_axis import AxisDetail, AxisFailure, StripAxis

STRETCH_METHOD = "tramos_indicio@1"
STRETCH_ID_PREFIX = "ti-"
STRETCH_ID_RE = re.compile(r"ti-[0-9a-f]{16}")

# --- Umbrales: valores iniciales NO validados, a revisar con el fundador (ADR 0089) ---------
STRETCH_STEP_M = 1.0
"""Troceo de cada trozo (como ADR 0084 §4)."""
STRETCH_MAX_OFFSET_FACTOR = 1.0
"""Una pieza vale si sus dos extremos están a ≤ max(factor × anchura media del elemento,
mínimo) del eje."""
STRETCH_MAX_OFFSET_MIN_M = 10.0
STRETCH_MAX_JUMP_M = 5.0
"""|m_b − m_a| mayor que esto = salto de proyección; la pieza no aporta intervalo."""
STRETCH_MERGE_GAP_M = 25.0
"""Huecos ≤ esto entre intervalos se funden (inclusivo)."""
STRETCH_MIN_LENGTH_M = 50.0
"""Un tramo más corto que esto (estricto) es `muy_corto`: se marca y se cuenta."""

AXIS_INDEX_CELL_M = 50.0

NoAxisReason = Literal[
    "sin_eje_via_no_pecuaria",
    "sin_eje_anejo",
    "sin_eje_tipo_desconocido",
    "sin_eje_sin_geometria",
    "sin_eje_no_ordenable",
    "sin_tramos_sobre_eje",
]
PieceReason = Literal[
    "indicio_sin_eje", "fuera_del_eje", "salto_de_proyeccion", "sin_longitud_sobre_eje"
]

_DECIMALS = 2


@dataclass(frozen=True)
class IndicioStretch:
    stretch_id: str
    km_start: float  # redondeado a 0,01; km_start < km_end
    km_end: float
    length_m: float
    too_short: bool
    municipality_code: str
    route_municipalities: tuple[str, ...]
    line: Line  # trozo del eje entre km_start y km_end, 0,01 m


@dataclass(frozen=True)
class PieceMapping:
    piece_index: int
    length_m: float
    stretch_id: str | None
    other_stretch_ids: tuple[str, ...]
    reason: PieceReason | None


@dataclass(frozen=True)
class IndicioStretches:
    record_id: str
    kind: DiscrepancyKind
    counterpart_source: SourceKind
    route_id: str | None
    no_axis_reason: NoAxisReason | None
    no_axis_detail: AxisDetail | None
    stretches: tuple[IndicioStretch, ...]  # por km_start
    pieces: tuple[PieceMapping, ...]  # uno por trozo de indicio_pieces, por k


@dataclass(frozen=True)
class MunicipalIndicioStretchReport:
    municipality_code: str
    discrepancy_criterion_id: str
    indicios: tuple[IndicioStretches, ...]  # orden del informe
    axes: tuple[StripAxis | AxisFailure, ...]  # solo las vías usadas, por route_id
    livestock_provenance: tuple[Provenance, ...]  # de los elementos usados, ordenada
    method: str = STRETCH_METHOD


def _half_up(value: float) -> int:
    return math.floor(value + 0.5)


def stretch_id(record_id: str, route_id: str, km_start: float, km_end: float) -> str:
    """`ti-` + 16 hex del sha256 de `tramos_indicio@1|<record_id>|<route_id>|<ini>|<fin>`,
    con los km a metros enteros por `floor(x + 0,5)` (no `round`, que redondea al par)."""
    key = f"{STRETCH_METHOD}|{record_id}|{route_id}|{_half_up(km_start)}|{_half_up(km_end)}"
    return STRETCH_ID_PREFIX + hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def _length(line: Line) -> float:
    return sum(math.dist(a, b) for a, b in zip(line, line[1:], strict=False))


class AxisProjector:
    """Proyección de puntos sobre la polilínea del eje (índice de rejilla de sus segmentos)."""

    def __init__(self, axis: StripAxis) -> None:
        self.line = axis.line
        self.cumulative: list[float] = [0.0]
        for a, b in zip(axis.line, axis.line[1:], strict=False):
            self.cumulative.append(self.cumulative[-1] + math.dist(a, b))
        items: list[tuple[BBox, int]] = []
        for i, (a, b) in enumerate(zip(axis.line, axis.line[1:], strict=False)):
            items.append(((min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])), i))
        self.index: GridIndex[int] = GridIndex.build(items, AXIS_INDEX_CELL_M)

    def project(self, point: Point, radius_m: float) -> tuple[float, float]:
        """(m, distancia) del punto más cercano del eje entre los segmentos cuya caja toca la
        del punto ampliada `radius_m`; empate de distancia → menor m. Sin ninguno, distancia
        infinita."""
        x, y = point
        best = (math.inf, math.inf)
        for i in self.index.query((x - radius_m, y - radius_m, x + radius_m, y + radius_m)):
            a, b = self.line[i], self.line[i + 1]
            dx, dy = b[0] - a[0], b[1] - a[1]
            span = dx * dx + dy * dy
            t = 0.0
            if span > 0.0:
                t = max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / span))
            distance = math.hypot(x - (a[0] + t * dx), y - (a[1] + t * dy))
            m = self.cumulative[i] + t * math.sqrt(span)
            if (distance, m) < (best[1], best[0]):
                best = (m, distance)
        return best

    def sub_line(self, start: float, end: float) -> Line:
        """Trozo del eje entre los km `start` y `end`, con los extremos interpolados."""
        points: list[Point] = [self.point_at(start)]
        first = bisect.bisect_right(self.cumulative, start)
        last = bisect.bisect_left(self.cumulative, end)
        points.extend(self.line[first:last])
        points.append(self.point_at(end))
        rounded = [(round(x, _DECIMALS) + 0.0, round(y, _DECIMALS) + 0.0) for x, y in points]
        return tuple(p for i, p in enumerate(rounded) if i == 0 or p != rounded[i - 1])

    def point_at(self, m: float) -> Point:
        total = self.cumulative[-1]
        m = max(0.0, min(total, m))
        i = min(bisect.bisect_right(self.cumulative, m) - 1, len(self.line) - 2)
        a, b = self.line[i], self.line[i + 1]
        span = self.cumulative[i + 1] - self.cumulative[i]
        t = 0.0 if span == 0.0 else (m - self.cumulative[i]) / span
        return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))


def _sub_pieces(piece: Line) -> list[tuple[Point, Point]]:
    """Cada segmento en ceil(L / `STRETCH_STEP_M`) piezas iguales (ADR 0084 §4)."""
    found: list[tuple[Point, Point]] = []
    for a, b in zip(piece, piece[1:], strict=False):
        length = math.dist(a, b)
        if length == 0.0:
            continue
        count = math.ceil(length / STRETCH_STEP_M)
        previous = a
        for j in range(1, count + 1):
            t = j / count
            current = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
            found.append((previous, current))
            previous = current
    return found


def max_offset_m(element_mean_width_m: float) -> float:
    return max(STRETCH_MAX_OFFSET_FACTOR * element_mean_width_m, STRETCH_MAX_OFFSET_MIN_M)


def without_axis(
    record_id: str,
    kind: DiscrepancyKind,
    counterpart_source: SourceKind,
    pieces: tuple[Line, ...],
    route_id: str | None,
    reason: NoAxisReason,
    detail: AxisDetail | None,
) -> IndicioStretches:
    """Indicio sin eje: conserva sus trozos tal cual, cada uno con `indicio_sin_eje`."""
    return IndicioStretches(
        record_id=record_id,
        kind=kind,
        counterpart_source=counterpart_source,
        route_id=route_id,
        no_axis_reason=reason,
        no_axis_detail=detail,
        stretches=(),
        pieces=tuple(
            PieceMapping(k, round(_length(piece), _DECIMALS) + 0.0, None, (), "indicio_sin_eje")
            for k, piece in enumerate(pieces)
        ),
    )


def compute_stretches(
    record_id: str,
    kind: DiscrepancyKind,
    counterpart_source: SourceKind,
    pieces: tuple[Line, ...],
    axis: StripAxis,
    element_mean_width_m: float,
    municipality_code: str,
    route_municipalities: tuple[str, ...],
    projector: AxisProjector | None = None,
) -> IndicioStretches:
    """Tramos de un indicio sobre el eje de su vía y la tabla trozo → tramo (ADR 0089 §5)."""
    projector = projector if projector is not None else AxisProjector(axis)
    radius = max_offset_m(element_mean_width_m)
    cache: dict[Point, tuple[float, float]] = {}

    def project(point: Point) -> tuple[float, float]:
        found = cache.get(point)
        if found is None:
            found = projector.project(point, radius)
            cache[point] = found
        return found

    # Por trozo: lista de (inicio, fin) de sus piezas válidas, y si alguna estaba dentro.
    per_piece: list[list[tuple[float, float]]] = []
    any_inside: list[bool] = []
    for piece in pieces:
        intervals: list[tuple[float, float]] = []
        inside = False
        for a, b in _sub_pieces(piece):
            m_a, d_a = project(a)
            m_b, d_b = project(b)
            if d_a > radius or d_b > radius:
                continue
            inside = True
            if abs(m_b - m_a) > STRETCH_MAX_JUMP_M:
                continue
            intervals.append((min(m_a, m_b), max(m_a, m_b)))
        per_piece.append(intervals)
        any_inside.append(inside)

    groups: list[list[float]] = []
    for start, end in sorted(interval for intervals in per_piece for interval in intervals):
        if groups and start <= groups[-1][1] + STRETCH_MERGE_GAP_M:
            groups[-1][1] = max(groups[-1][1], end)
        else:
            groups.append([start, end])

    stretches: list[IndicioStretch] = []
    group_stretch: list[int | None] = []
    for start, end in groups:
        km_start = round(start, _DECIMALS) + 0.0
        km_end = round(end, _DECIMALS) + 0.0
        if not km_start < km_end:
            group_stretch.append(None)
            continue
        length = round(km_end - km_start, _DECIMALS) + 0.0
        group_stretch.append(len(stretches))
        stretches.append(
            IndicioStretch(
                stretch_id=stretch_id(record_id, axis.route_id, start, end),
                km_start=km_start,
                km_end=km_end,
                length_m=length,
                too_short=length < STRETCH_MIN_LENGTH_M,
                municipality_code=municipality_code,
                route_municipalities=route_municipalities,
                line=projector.sub_line(km_start, km_end),
            )
        )
    if len({s.stretch_id for s in stretches}) != len(stretches):
        raise ValueError("dos tramos del mismo indicio darían el mismo id")

    starts = [g[0] for g in groups]
    mappings: list[PieceMapping] = []
    for k, piece in enumerate(pieces):
        weights: dict[int, tuple[float, int]] = {}
        for start, end in per_piece[k]:
            position = group_stretch[bisect.bisect_right(starts, start) - 1]
            if position is None:
                continue
            length, count = weights.get(position, (0.0, 0))
            weights[position] = (length + (end - start), count + 1)
        piece_length = round(_length(piece), _DECIMALS) + 0.0
        if not weights:
            reason: PieceReason
            if not _sub_pieces(piece):
                reason = "sin_longitud_sobre_eje"
            elif not any_inside[k]:
                reason = "fuera_del_eje"
            elif not per_piece[k]:
                reason = "salto_de_proyeccion"
            else:
                reason = "sin_longitud_sobre_eje"
            mappings.append(PieceMapping(k, piece_length, None, (), reason))
            continue
        ranked = sorted(weights, key=lambda p: (-weights[p][0], -weights[p][1], p))
        main = ranked[0]
        others = sorted(p for p in ranked[1:])
        mappings.append(
            PieceMapping(
                k,
                piece_length,
                stretches[main].stretch_id,
                tuple(stretches[p].stretch_id for p in others),
                None,
            )
        )

    return IndicioStretches(
        record_id=record_id,
        kind=kind,
        counterpart_source=counterpart_source,
        route_id=axis.route_id,
        no_axis_reason=None if stretches else "sin_tramos_sobre_eje",
        no_axis_detail=None,
        stretches=tuple(stretches),
        pieces=tuple(mappings),
    )

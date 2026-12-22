"""Tramos continuos y ordenados de un indicio sobre el eje de su vía (historia #458, ADR 0091).

Cada trozo del indicio (`indicio_pieces`, #414) se trocea en piezas de `STRETCH_STEP_M`; cada
pieza se proyecta sobre el eje de la vía (`strip_axis`) y aporta un intervalo de km. Los
intervalos del indicio se unen y se funden con huecos de hasta `STRETCH_MERGE_GAP_M`: los dos
bordes de una franja y el anillo del pseudo-eje caen sobre el mismo intervalo y se unifican
solos. Una tabla lleva cada trozo (record_id, k) a su tramo.

Desde #904 (ADR 0160) una vía puede tener ejes secundarios (ramales y partes separadas): cada
pieza se proyecta sobre el eje más cercano que la admite y todo (intervalos, tramos, grupos
descartados) va por eje. En una vía sin ejes secundarios nada cambia.

Puro y determinista: solo stdlib y `domain`. Sin red, sin LLM.
"""

import bisect
import hashlib
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final, Literal

from parcel_intel.domain.discrepancy import DiscrepancyKind
from parcel_intel.domain.discrepancy_criterion import SourceKind
from parcel_intel.domain.geometry import BBox, Line, Point, Ring
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.spatial_index import GridIndex
from parcel_intel.domain.strip_axis import (
    AXIS_DENSIFY_STEP_M,
    AXIS_METHOD,
    AXIS_PART_MAX_GAP_M,
    AXIS_SIMPLIFY_M,
    AXIS_SPUR_FACTOR,
    AXIS_SPUR_MIN_M,
    AxisDetail,
    AxisFailure,
    StripAxis,
    axis_key,
)

STRETCH_METHOD = "tramos_indicio@4"
STRETCH_ID_KEY = "tramos_indicio@1"
"""Clave del hash del id `ti-`: fija desde @1 para que los ids no cambien al subir de método."""
STRETCH_ID_PREFIX = "ti-"
STRETCH_ID_RE = re.compile(r"ti-[0-9a-f]{16}")

# --- Umbrales: valores iniciales NO validados, a revisar con el fundador (ADR 0091) ---------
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
STRETCH_DISCARD_BELOW_M = 10.0
"""Un grupo de km más corto que esto (estricto) no es tramo: no se escribe ni se publica
(ADR 0149, historia #843). Valor inicial NO validado: la incertidumbre del propio método
(`STRETCH_MAX_OFFSET_MIN_M`, `STRETCH_MAX_JUMP_M`). Cambiarlo sube `STRETCH_METHOD`."""

AXIS_INDEX_CELL_M = 50.0

NoAxisReason = Literal[
    "sin_eje_via_no_pecuaria",
    "sin_eje_anejo",
    "sin_eje_tipo_desconocido",
    "sin_eje_sin_geometria",
    "sin_eje_no_ordenable",
    "sin_tramos_sobre_eje",
    "sin_tramos_en_municipio",
    "sin_tramos_significativos",
]
PieceReason = Literal[
    "indicio_sin_eje",
    "fuera_del_eje",
    "salto_de_proyeccion",
    "sin_longitud_sobre_eje",
    "tramo_fuera_del_municipio",
    "tramo_no_significativo",
]

UNPUBLISHED_NO_AXIS_REASONS: Final[frozenset[str]] = frozenset(
    {"sin_tramos_en_municipio", "sin_tramos_significativos"}
)
"""Motivos de indicio sin tramos que lo dejan fuera de la publicación (#793, #843)."""

_DECIMALS = 2
_SHARE_DECIMALS = 3
_KM_TOLERANCE = 0.01
_MAX_BANDS = 200
RING_BAND_M = 50.0
"""Alto de las bandas de y del índice de aristas del límite municipal."""


@dataclass(frozen=True, order=True)
class KmInterval:
    """Intervalo de km (0,01 m) sobre un eje de la vía: 0 = principal (ADR 0160 §3)."""

    axis: int
    start: float
    end: float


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
    share_in_municipality: float = 1.0
    """Parte de la longitud del tramo dentro del límite del municipio (0–1, 3 decimales;
    ADR 0091, enmienda #793). Un tramo escrito nunca tiene 0."""
    axis: int = 0
    """Eje de la vía sobre el que va el tramo (0 = principal; ADR 0160). Un tramo nunca pasa
    de un eje a otro."""


@dataclass(frozen=True)
class PieceMapping:
    piece_index: int
    length_m: float
    stretch_id: str | None
    other_stretch_ids: tuple[str, ...]
    reason: PieceReason | None
    km_intervals: tuple[KmInterval, ...] = ()
    """Km de los ejes que cubre el trozo: unión de sus piezas válidas fundida a
    `STRETCH_MERGE_GAP_M` dentro de cada eje, a 0,01 m, por (eje, inicio) y sin solapes en un
    mismo eje. `()` si lleva motivo."""


@dataclass(frozen=True)
class IndicioStretches:
    record_id: str
    kind: DiscrepancyKind
    counterpart_source: SourceKind
    route_id: str | None
    no_axis_reason: NoAxisReason | None
    no_axis_detail: AxisDetail | None
    stretches: tuple[IndicioStretch, ...]  # por (axis, km_start)
    pieces: tuple[PieceMapping, ...]  # uno por trozo de indicio_pieces, por k
    discarded_km: tuple[KmInterval, ...] = ()
    """Km (0,01 m) de los grupos descartados por medir < `STRETCH_DISCARD_BELOW_M`, por
    (eje, inicio) (ADR 0149). Solo para el rastro y los recuentos: nunca se publica."""


def dominant_axis(intervals: Sequence[KmInterval]) -> int:
    """Eje con más km de `intervals` (empate: el número menor; 0 si no hay ninguno). Para los
    registros de un solo eje de los ficheros de revisión (#904, ADR 0160)."""
    totals: dict[int, float] = {}
    for interval in intervals:
        totals[interval.axis] = totals.get(interval.axis, 0.0) + interval.end - interval.start
    return min(totals, key=lambda axis: (-totals[axis], axis)) if totals else 0


def principal_axis_only(entry: IndicioStretches) -> tuple[IndicioStretches, int]:
    """Guarda de publicación de la hija A de #902 (#904, ADR 0160 §6 y §10): hasta que la #905
    publique los ejes secundarios con sus textos y su marca, `publicar-discrepancias` solo ve
    el eje principal. Quita los tramos con `axis != 0`, los km de otros ejes de cada trozo y
    de los descartados; un trozo que solo caía en tramos quitados pasa a `fuera_del_eje`, y un
    indicio que se queda sin tramos (y sin motivo) pasa a `sin_tramos_sobre_eje`: se publica
    entero, como antes de #904. Devuelve la entrada y cuántos tramos ha quitado. Una entrada sin
    nada fuera del eje principal sale tal cual, el mismo objeto."""
    dropped = {s.stretch_id for s in entry.stretches if s.axis != 0}
    if not dropped and all(
        i.axis == 0
        for i in (*entry.discarded_km, *(k for p in entry.pieces for k in p.km_intervals))
    ):
        return entry, 0
    pieces = []
    for piece in entry.pieces:
        kept = [i for i in (piece.stretch_id, *piece.other_stretch_ids) if i not in dropped]
        if piece.stretch_id is not None and not kept:
            pieces.append(
                replace(
                    piece,
                    stretch_id=None,
                    other_stretch_ids=(),
                    reason="fuera_del_eje",
                    km_intervals=(),
                )
            )
            continue
        pieces.append(
            replace(
                piece,
                stretch_id=kept[0] if kept else None,
                other_stretch_ids=tuple(i for i in kept[1:] if i is not None),
                km_intervals=tuple(i for i in piece.km_intervals if i.axis == 0),
            )
        )
    stretches = tuple(s for s in entry.stretches if s.axis == 0)
    reason = entry.no_axis_reason
    if not stretches and reason is None:
        reason = "sin_tramos_sobre_eje"
    guarded = replace(
        entry,
        no_axis_reason=reason,
        stretches=stretches,
        pieces=tuple(pieces),
        discarded_km=tuple(i for i in entry.discarded_km if i.axis == 0),
    )
    return guarded, len(dropped)


def stretches_unpublished(entry: IndicioStretches) -> bool:
    """El indicio no se publica: no le queda ningún tramo dentro del municipio o con
    longitud significativa (#793, #843)."""
    return entry.no_axis_reason in UNPUBLISHED_NO_AXIS_REASONS


@dataclass(frozen=True)
class MunicipalIndicioStretchReport:
    municipality_code: str
    discrepancy_criterion_id: str
    indicios: tuple[IndicioStretches, ...]  # orden del informe
    axes: tuple[StripAxis | AxisFailure, ...]  # solo las vías usadas, por route_id
    livestock_provenance: tuple[Provenance, ...]  # de los elementos usados, ordenada
    method: str = STRETCH_METHOD


class MunicipalityRings:
    """Aristas de los anillos del límite de un municipio, indexadas por bandas de y de
    `RING_BAND_M` (historia #793): se construye una vez por municipio y sirve para medir
    muchos tramos. Dentro = dentro de alguno de los anillos (como `point_in_any_ring`)."""

    def __init__(self, rings: tuple[Ring, ...]) -> None:
        self.rings = rings
        self._bands: dict[int, list[tuple[int, int, float, float, float, float]]] = {}
        self._long: list[tuple[int, int, float, float, float, float]] = []
        """Aristas de más de `_MAX_BANDS` bandas: se miran siempre, sin repartirlas."""
        for ring_index, ring in enumerate(rings):
            n = len(ring)
            for i in range(n):
                (x1, y1), (x2, y2) = ring[i], ring[(i + 1) % n]
                if y1 == y2 and x1 == x2:
                    continue
                low = math.floor(min(y1, y2) / RING_BAND_M)
                high = math.floor(max(y1, y2) / RING_BAND_M)
                edge = (ring_index, i, x1, y1, x2, y2)
                if high - low > _MAX_BANDS:
                    self._long.append(edge)
                    continue
                for band in range(low, high + 1):
                    self._bands.setdefault(band, []).append(edge)

    def contains(self, point: Point) -> bool:
        """Mismo resultado que `point_in_any_ring` (ray casting por anillo)."""
        x, y = point
        parity: set[int] = set()
        near = (*self._bands.get(math.floor(y / RING_BAND_M), ()), *self._long)
        for ring_index, _, x1, y1, x2, y2 in near:
            if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                parity ^= {ring_index}
        return bool(parity)

    def crossings(self, a: Point, b: Point) -> list[float]:
        """Parámetros t en (0, 1) donde el segmento `a`-`b` cruza una arista del límite,
        ordenados y sin repetidos."""
        low = math.floor(min(a[1], b[1]) / RING_BAND_M)
        high = math.floor(max(a[1], b[1]) / RING_BAND_M)
        seen: set[tuple[int, int]] = set()
        found: set[float] = set()
        dx, dy = b[0] - a[0], b[1] - a[1]
        min_x, max_x = min(a[0], b[0]), max(a[0], b[0])
        candidates = [self._bands.get(band, ()) for band in range(low, high + 1)] + [self._long]
        for edges in candidates:
            for ring_index, i, x1, y1, x2, y2 in edges:
                if (ring_index, i) in seen:
                    continue
                seen.add((ring_index, i))
                if max(x1, x2) < min_x or min(x1, x2) > max_x:
                    continue
                ex, ey = x2 - x1, y2 - y1
                denominator = dx * ey - dy * ex
                if denominator == 0.0:
                    continue  # paralelos: lo resuelve el punto medio de cada subsegmento
                t = ((x1 - a[0]) * ey - (y1 - a[1]) * ex) / denominator
                u = ((x1 - a[0]) * dy - (y1 - a[1]) * dx) / denominator
                if 0.0 < t < 1.0 and 0.0 <= u <= 1.0:
                    found.add(t)
        return sorted(found)


def line_share_inside(line: Line, rings: tuple[Ring, ...] | MunicipalityRings) -> float:
    """Longitud de `line` dentro de los anillos / longitud total, exacta (historia #793, CA6):
    cada segmento se corta en sus cruces con las aristas y cada subsegmento se clasifica por
    su punto medio. 0.0 si la línea no tiene longitud."""
    index = rings if isinstance(rings, MunicipalityRings) else MunicipalityRings(rings)
    total = 0.0
    inside = 0.0
    for a, b in zip(line, line[1:], strict=False):
        length = math.dist(a, b)
        if length == 0.0:
            continue
        total += length
        cuts = [0.0, *index.crossings(a, b), 1.0]
        for t0, t1 in zip(cuts, cuts[1:], strict=False):
            tm = (t0 + t1) / 2
            middle = (a[0] + tm * (b[0] - a[0]), a[1] + tm * (b[1] - a[1]))
            if index.contains(middle):
                inside += (t1 - t0) * length
    if total == 0.0:
        return 0.0
    return min(1.0, inside / total)


def _half_up(value: float) -> int:
    return math.floor(value + 0.5)


def stretch_id(record_id: str, route_id: str, km_start: float, km_end: float) -> str:
    """`ti-` + 16 hex del sha256 de `tramos_indicio@1|<record_id>|<route_id>|<ini>|<fin>`,
    con los km a metros enteros por `floor(x + 0,5)` (no `round`, que redondea al par)."""
    key = f"{STRETCH_ID_KEY}|{record_id}|{route_id}|{_half_up(km_start)}|{_half_up(km_end)}"
    return STRETCH_ID_PREFIX + hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def _merge_intervals(intervals: Iterable[tuple[float, float]]) -> list[list[float]]:
    """Funde intervalos con huecos <= `STRETCH_MERGE_GAP_M` (inclusivo)."""
    groups: list[list[float]] = []
    for start, end in sorted(intervals):
        if groups and start <= groups[-1][1] + STRETCH_MERGE_GAP_M:
            groups[-1][1] = max(groups[-1][1], end)
        else:
            groups.append([start, end])
    return groups


def _length(line: Line) -> float:
    return sum(math.dist(a, b) for a, b in zip(line, line[1:], strict=False))


class AxisProjector:
    """Proyección de puntos sobre la polilínea del eje (índice de rejilla de sus segmentos).
    Con un `StripAxis`, la de su eje principal; con una `Line`, la de esa línea."""

    def __init__(self, axis: StripAxis | Line) -> None:
        line = axis.line if isinstance(axis, StripAxis) else axis
        self.line = line
        self.cumulative: list[float] = [0.0]
        for a, b in zip(line, line[1:], strict=False):
            self.cumulative.append(self.cumulative[-1] + math.dist(a, b))
        items: list[tuple[BBox, int]] = []
        for i, (a, b) in enumerate(zip(line, line[1:], strict=False)):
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
        return _sub_line(self.line, self.cumulative, start, end)

    def point_at(self, m: float) -> Point:
        return _point_at(self.line, self.cumulative, m)


class AxisSetProjector:
    """Un `AxisProjector` por eje de la vía (0 = principal y los secundarios por número) y la
    regla de elección de eje de una pieza (ADR 0160 §3)."""

    def __init__(self, axis: StripAxis) -> None:
        self.axis = axis
        self.numbers: tuple[int, ...] = (0, *(s.number for s in axis.secondary))
        self._projectors: dict[int, AxisProjector] = {0: AxisProjector(axis.line)}
        self._parents: dict[int, int] = {}
        for secondary in axis.secondary:
            self._projectors[secondary.number] = AxisProjector(secondary.line)
            if secondary.kind == "ramal" and secondary.parent is not None:
                self._parents[secondary.number] = secondary.parent

    def project(self, point: Point, radius_m: float) -> tuple[tuple[float, float], ...]:
        """(m, distancia) del punto sobre cada eje, en el orden de `numbers`."""
        return tuple(self._projectors[n].project(point, radius_m) for n in self.numbers)

    def choose(
        self,
        at_a: Sequence[tuple[float, float]],
        at_b: Sequence[tuple[float, float]],
        radius_m: float,
    ) -> int | None:
        """Posición (en `numbers`) del eje de una pieza con extremos proyectados `at_a` y
        `at_b`; None si ningún eje la admite. Candidatos: los ejes con los dos extremos a
        ≤ `radius_m`. Un ramal deja de serlo si algún extremo cae a menos de `radius_m` de su
        km 0 y su padre también es candidato (zona de empalme). Gana la menor distancia
        máxima de los dos extremos; empate, el número menor."""
        candidates = {
            i for i in range(len(self.numbers)) if at_a[i][1] <= radius_m and at_b[i][1] <= radius_m
        }
        index = {n: i for i, n in enumerate(self.numbers)}
        kept = [
            i
            for i in sorted(candidates)
            if not (
                self.numbers[i] in self._parents
                and index[self._parents[self.numbers[i]]] in candidates
                and min(at_a[i][0], at_b[i][0]) < radius_m
            )
        ]
        if not kept:
            return None
        return min(kept, key=lambda i: (max(at_a[i][1], at_b[i][1]), self.numbers[i]))

    def sub_line(self, axis: int, start: float, end: float) -> Line:
        return self._projectors[axis].sub_line(start, end)


def _cumulative(line: Line) -> list[float]:
    cumulative = [0.0]
    for a, b in zip(line, line[1:], strict=False):
        cumulative.append(cumulative[-1] + math.dist(a, b))
    return cumulative


def _point_at(line: Line, cumulative: Sequence[float], m: float) -> Point:
    total = cumulative[-1]
    m = max(0.0, min(total, m))
    i = min(bisect.bisect_right(cumulative, m) - 1, len(line) - 2)
    a, b = line[i], line[i + 1]
    span = cumulative[i + 1] - cumulative[i]
    t = 0.0 if span == 0.0 else (m - cumulative[i]) / span
    return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))


def point_along(line: Line, m: float) -> Point:
    """Punto de `line` a `m` metros de su primer punto, a lo largo de ella. `m` fuera de la
    línea se recorta a sus extremos (historia #745)."""
    if len(line) < 2:
        if not line:
            raise ValueError("point_along: la línea está vacía")
        return line[0]
    return _point_at(line, _cumulative(line), m)


def _sub_line(line: Line, cumulative: Sequence[float], start: float, end: float) -> Line:
    points: list[Point] = [_point_at(line, cumulative, start)]
    first = bisect.bisect_right(cumulative, start)
    last = bisect.bisect_left(cumulative, end)
    points.extend(line[first:last])
    points.append(_point_at(line, cumulative, end))
    rounded = [(round(x, _DECIMALS) + 0.0, round(y, _DECIMALS) + 0.0) for x, y in points]
    return tuple(p for i, p in enumerate(rounded) if i == 0 or p != rounded[i - 1])


def line_between(line: Line, start_m: float, end_m: float) -> Line:
    """Trozo de `line` entre las distancias `start_m` y `end_m` medidas a lo largo de ella
    desde su primer punto, con los extremos interpolados y a 0,01 m (la misma regla que el
    trozo de eje de un tramo, `AxisProjector.sub_line`; historia #416)."""
    if len(line) < 2:
        raise ValueError("line_between: la línea necesita al menos dos puntos")
    return _sub_line(line, _cumulative(line), start_m, end_m)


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
    municipality_rings: tuple[Ring, ...] | MunicipalityRings,
    projector: AxisSetProjector | None = None,
) -> IndicioStretches:
    """Tramos de un indicio sobre los ejes de su vía y la tabla trozo → tramo (ADR 0091 §5;
    ejes secundarios, ADR 0160 §3).

    Cada pieza va al eje que elige `AxisSetProjector.choose`; los intervalos se funden, se
    miden y se descartan dentro de cada eje. Cada tramo mide su `share_in_municipality`
    contra `municipality_rings` (el límite del informe); el de parte 0 no se escribe y sus
    trozos llevan `tramo_fuera_del_municipio`; sin ningún tramo que quede, el indicio es
    `sin_tramos_en_municipio` (enmienda #793). Un grupo dentro que mide <
    `STRETCH_DISCARD_BELOW_M` tampoco se escribe: sus km van a `discarded_km`, sus trozos
    llevan `tramo_no_significativo` y, sin otro tramo ni grupo fuera, el indicio es
    `sin_tramos_significativos` (ADR 0149)."""
    rings = (
        municipality_rings
        if isinstance(municipality_rings, MunicipalityRings)
        else MunicipalityRings(municipality_rings)
    )
    projector = projector if projector is not None else AxisSetProjector(axis)
    numbers = projector.numbers
    radius = max_offset_m(element_mean_width_m)
    cache: dict[Point, tuple[tuple[float, float], ...]] = {}

    def project(point: Point) -> tuple[tuple[float, float], ...]:
        found = cache.get(point)
        if found is None:
            found = projector.project(point, radius)
            cache[point] = found
        return found

    # Por trozo: lista de (eje, inicio, fin) de sus piezas válidas, y si alguna estaba dentro.
    per_piece: list[list[tuple[int, float, float]]] = []
    any_inside: list[bool] = []
    for piece in pieces:
        intervals: list[tuple[int, float, float]] = []
        inside = False
        for a, b in _sub_pieces(piece):
            at_a, at_b = project(a), project(b)
            chosen = projector.choose(at_a, at_b, radius)
            if chosen is None:
                continue
            inside = True
            m_a, m_b = at_a[chosen][0], at_b[chosen][0]
            if abs(m_b - m_a) > STRETCH_MAX_JUMP_M:
                continue
            intervals.append((numbers[chosen], min(m_a, m_b), max(m_a, m_b)))
        per_piece.append(intervals)
        any_inside.append(inside)

    groups: list[tuple[int, float, float]] = []
    for number in numbers:
        merged = _merge_intervals(
            (start, end)
            for intervals in per_piece
            for axis_number, start, end in intervals
            if axis_number == number
        )
        groups.extend((number, start, end) for start, end in merged)

    stretches: list[IndicioStretch] = []
    group_stretch: list[int | None] = []
    outside_groups: set[int] = set()  # grupos con tramo, descartado por caer fuera del municipio
    short_groups: set[int] = set()  # grupos dentro, descartados por cortos (ADR 0149)
    discarded_km: list[KmInterval] = []
    for group_index, (number, start, end) in enumerate(groups):
        km_start = round(start, _DECIMALS) + 0.0
        km_end = round(end, _DECIMALS) + 0.0
        if not km_start < km_end:
            group_stretch.append(None)
            continue
        length = round(km_end - km_start, _DECIMALS) + 0.0
        line = projector.sub_line(number, km_start, km_end)
        share = round(line_share_inside(line, rings), _SHARE_DECIMALS) + 0.0
        if share == 0.0:
            group_stretch.append(None)
            outside_groups.add(group_index)
            continue
        if length < STRETCH_DISCARD_BELOW_M:
            group_stretch.append(None)
            short_groups.add(group_index)
            discarded_km.append(KmInterval(number, km_start, km_end))
            continue
        group_stretch.append(len(stretches))
        stretches.append(
            IndicioStretch(
                stretch_id=stretch_id(record_id, axis_key(axis.route_id, number), start, end),
                km_start=km_start,
                km_end=km_end,
                length_m=length,
                too_short=length < STRETCH_MIN_LENGTH_M,
                municipality_code=municipality_code,
                route_municipalities=route_municipalities,
                line=line,
                share_in_municipality=share,
                axis=number,
            )
        )
    if len({s.stretch_id for s in stretches}) != len(stretches):
        raise ValueError("dos tramos del mismo indicio darían el mismo id")

    starts: dict[int, list[tuple[float, int]]] = {}
    for group_index, (number, start, _) in enumerate(groups):
        starts.setdefault(number, []).append((start, group_index))
    mappings: list[PieceMapping] = []
    for k, piece in enumerate(pieces):
        weights: dict[int, tuple[float, int]] = {}
        kept_intervals: dict[int, list[tuple[float, float]]] = {}
        in_outside = False
        in_short = False
        for number, start, end in per_piece[k]:
            axis_starts = starts[number]
            position_in_axis = bisect.bisect_right(axis_starts, (start, math.inf)) - 1
            group = axis_starts[position_in_axis][1]
            if group in outside_groups:
                in_outside = True
                continue
            if group in short_groups:
                in_short = True
                continue
            position = group_stretch[group]
            if position is None:
                continue
            kept_intervals.setdefault(number, []).append((start, end))
            length, count = weights.get(position, (0.0, 0))
            weights[position] = (length + (end - start), count + 1)
        piece_length = round(_length(piece), _DECIMALS) + 0.0
        km_intervals: list[KmInterval] = []
        for number in sorted(kept_intervals):
            for start, end in _merge_intervals(kept_intervals[number]):
                km_a, km_b = round(start, _DECIMALS) + 0.0, round(end, _DECIMALS) + 0.0
                if km_a < km_b:
                    km_intervals.append(KmInterval(number, km_a, km_b))
        if not weights:
            reason: PieceReason
            if in_outside:
                reason = "tramo_fuera_del_municipio"
            elif in_short:
                reason = "tramo_no_significativo"
            elif not _sub_pieces(piece):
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
                tuple(km_intervals),
            )
        )

    no_axis_reason: NoAxisReason | None = None
    if not stretches:
        if outside_groups:
            no_axis_reason = "sin_tramos_en_municipio"
        elif short_groups:
            no_axis_reason = "sin_tramos_significativos"
        else:
            no_axis_reason = "sin_tramos_sobre_eje"
    return IndicioStretches(
        record_id=record_id,
        kind=kind,
        counterpart_source=counterpart_source,
        route_id=axis.route_id,
        no_axis_reason=no_axis_reason,
        no_axis_detail=None,
        stretches=tuple(stretches),
        pieces=tuple(mappings),
        discarded_km=tuple(discarded_km),
    )


# --- Lectura del fichero de tramos por `publicar-discrepancias` (historia #459, ADR 0097) ---

STRETCH_FILE_MISSING = "sin fichero de tramos; ejecuta tramos-indicio"
STRETCH_FILE_INVALID = "fichero de tramos no válido; vuelve a ejecutar tramos-indicio"
STRETCH_FILE_MISMATCH = (
    "el fichero de tramos no corresponde al informe; vuelve a ejecutar tramos-indicio"
)
STRETCH_FILE_METHOD = "fichero de tramos de otro método; vuelve a ejecutar tramos-indicio"

_ROUTE_ID_RE = re.compile(r"vp-\S+")
_NO_AXIS_REASONS: frozenset[str] = frozenset(
    {
        "sin_eje_via_no_pecuaria",
        "sin_eje_anejo",
        "sin_eje_tipo_desconocido",
        "sin_eje_sin_geometria",
        "sin_eje_no_ordenable",
        "sin_tramos_sobre_eje",
        "sin_tramos_en_municipio",
        "sin_tramos_significativos",
    }
)
_PIECE_REASONS: frozenset[str] = frozenset(
    {
        "indicio_sin_eje",
        "fuera_del_eje",
        "salto_de_proyeccion",
        "sin_longitud_sobre_eje",
        "tramo_fuera_del_municipio",
        "tramo_no_significativo",
    }
)


def stretch_thresholds() -> dict[str, float]:
    """Umbrales de #458 con las claves del fichero interno (`umbrales`, sin la nota). Un
    fichero con otros valores es de otro método (ADR 0097 §8)."""
    return {
        "paso_densificado_m": AXIS_DENSIFY_STEP_M,
        "factor_espolon": AXIS_SPUR_FACTOR,
        "espolon_minimo_m": AXIS_SPUR_MIN_M,
        "simplificacion_m": AXIS_SIMPLIFY_M,
        "hueco_max_partes_m": AXIS_PART_MAX_GAP_M,
        "paso_trozo_m": STRETCH_STEP_M,
        "factor_distancia_eje": STRETCH_MAX_OFFSET_FACTOR,
        "distancia_eje_minima_m": STRETCH_MAX_OFFSET_MIN_M,
        "salto_max_m": STRETCH_MAX_JUMP_M,
        "hueco_fusion_m": STRETCH_MERGE_GAP_M,
        "longitud_minima_m": STRETCH_MIN_LENGTH_M,
        "longitud_descarte_m": STRETCH_DISCARD_BELOW_M,
    }


@dataclass(frozen=True)
class IndicioStretchFile:
    """Lo que `publicar-discrepancias` lee del fichero INTERNO de tramos (#458). No lleva
    `axes` (el fichero no guarda la línea del eje): no es `MunicipalIndicioStretchReport`."""

    municipality_code: str
    discrepancy_criterion_id: str
    method: str  # debe ser STRETCH_METHOD
    axis_method: str  # debe ser AXIS_METHOD
    thresholds: tuple[tuple[str, float], ...]  # `umbrales` del fichero, por clave
    indicios: tuple[IndicioStretches, ...]  # orden del fichero = orden del informe
    secondary_axes: tuple[tuple[str, tuple[int, ...]], ...] = ()
    """(vía, números de sus ejes secundarios) de las entradas de `ejes` con eje, por vía
    (ADR 0160 §5). Un tramo o un intervalo de un eje que no está aquí no es válido."""


class StretchFileMismatchError(ValueError):
    """Fichero de tramos caducado o incoherente. `reason` es fijo, sin ids."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _check_indicio_stretches(
    indicio: IndicioStretches,
    municipality_code: str,
    secondary_axes: Mapping[str, tuple[int, ...]] | None = None,
) -> None:
    """Invariantes de un indicio del fichero; `STRETCH_FILE_INVALID` si no se cumplen. Todo se
    comprueba dentro de cada eje (ADR 0160 §5): tramos por (eje, km) sin solapes en un eje,
    intervalos de trozo dentro de un tramo del mismo eje y ejes que existen en la vía."""
    invalid = StretchFileMismatchError(STRETCH_FILE_INVALID)
    if indicio.no_axis_reason is not None and indicio.no_axis_reason not in _NO_AXIS_REASONS:
        raise invalid
    if (indicio.no_axis_reason is None) != bool(indicio.stretches):
        raise invalid  # motivo y tramos a la vez, o ninguno de los dos
    if indicio.stretches and (
        indicio.route_id is None or not _ROUTE_ID_RE.fullmatch(indicio.route_id)
    ):
        raise invalid
    known = {0, *(secondary_axes or {}).get(indicio.route_id or "", ())}
    previous: tuple[int, float] | None = None
    ids: set[str] = set()
    for stretch in indicio.stretches:
        if (
            stretch.axis not in known
            or not STRETCH_ID_RE.fullmatch(stretch.stretch_id)
            or stretch.stretch_id in ids
            or not stretch.km_start < stretch.km_end
            or (previous is not None and not previous < (stretch.axis, stretch.km_start))
            or len(stretch.line) < 2
            or not 0.0 < stretch.share_in_municipality <= 1.0
            or stretch.municipality_code != municipality_code
        ):
            raise invalid
        ids.add(stretch.stretch_id)
        previous = (stretch.axis, stretch.km_end)
    previous = None
    for discarded in indicio.discarded_km:
        km_a, km_b = discarded.start, discarded.end
        if (
            discarded.axis not in known
            or not km_a < km_b
            or not km_b - km_a < STRETCH_DISCARD_BELOW_M
            or (previous is not None and not previous < (discarded.axis, km_a))
            or any(
                s.axis == discarded.axis and km_a < s.km_end and s.km_start < km_b
                for s in indicio.stretches
            )
        ):
            raise invalid
        previous = (discarded.axis, km_b)
    if indicio.no_axis_reason == "sin_tramos_significativos" and not indicio.discarded_km:
        raise invalid
    for piece in indicio.pieces:
        if piece.reason is not None and piece.reason not in _PIECE_REASONS:
            raise invalid
        if piece.reason == "tramo_no_significativo" and not indicio.discarded_km:
            raise invalid
        if piece.reason is not None and piece.km_intervals:
            raise invalid  # un trozo con motivo no cubre km
        previous = None
        for interval in piece.km_intervals:
            km_a, km_b = interval.start, interval.end
            if (
                interval.axis not in known
                or not km_a < km_b
                or (previous is not None and not previous < (interval.axis, km_a))
                or not any(
                    s.axis == interval.axis
                    and s.km_start - _KM_TOLERANCE <= km_a
                    and km_b <= s.km_end + _KM_TOLERANCE
                    for s in indicio.stretches
                )
            ):
                raise invalid
            previous = (interval.axis, km_b)
        if (piece.stretch_id is None) == (piece.reason is None):
            raise invalid  # un trozo va a un tramo o lleva motivo, nunca las dos cosas
        if piece.stretch_id is not None and piece.stretch_id not in ids:
            raise invalid
        if any(other not in ids for other in piece.other_stretch_ids):
            raise invalid


def check_stretch_file(
    file: IndicioStretchFile,
    municipality_code: str,
    criterion_id: str,
    indicios: Sequence[tuple[str, DiscrepancyKind, SourceKind, int]],
) -> None:
    """El fichero de tramos es el del informe interno de hoy (ADR 0091, Consecuencias).

    `indicios` = (record_id, tipo, fuente contraparte, nº de trozos de `indicio_pieces(zona
    interna)`) de cada indicio publicado, en orden canónico. Lanza `StretchFileMismatchError`
    con un motivo fijo: `STRETCH_FILE_METHOD` (otro método, método de eje o umbrales),
    `STRETCH_FILE_MISMATCH` (otro municipio o criterio, otra secuencia de record_id, otro tipo,
    contraparte o nº de trozos) o `STRETCH_FILE_INVALID` (invariantes de los tramos)."""
    if (
        file.method != STRETCH_METHOD
        or file.axis_method != AXIS_METHOD
        or dict(file.thresholds) != stretch_thresholds()
    ):
        raise StretchFileMismatchError(STRETCH_FILE_METHOD)
    if (
        file.municipality_code != municipality_code
        or file.discrepancy_criterion_id != criterion_id
        or len(file.indicios) != len(indicios)
    ):
        raise StretchFileMismatchError(STRETCH_FILE_MISMATCH)
    for indicio, (record_id, kind, counterpart, piece_count) in zip(
        file.indicios, indicios, strict=True
    ):
        if (
            indicio.record_id != record_id
            or indicio.kind != kind
            or indicio.counterpart_source != counterpart
            or tuple(p.piece_index for p in indicio.pieces) != tuple(range(piece_count))
        ):
            raise StretchFileMismatchError(STRETCH_FILE_MISMATCH)
    secondary = dict(file.secondary_axes)
    for indicio in file.indicios:
        _check_indicio_stretches(indicio, municipality_code, secondary)

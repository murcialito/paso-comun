"""Retirada de trozos de indicio en zona edificada, urbana o urbanizable (historia #416,
ADR 0128).

La decisión es **por trozo** (`indicio_pieces`, ADR 0084 §2) con las dos señales ya
calculadas: la marca de zona edificada (#414, ADR 0084) y la categoría predominante del
planeamiento por trozo (#415, ADR 0096). Lo publicado es por tramo sobre el eje de la IDEM
(ADR 0097) o, sin eje, la zona entera; el puente son los intervalos de km de cada trozo (#729).
A cada tramo se le restan los km de los trozos retirados: no se recalcula el eje, no se pide
nada a Catastro y ningún fichero interno cambia.

Desde #706 (ADR 0130), además, en los trozos que se publican se recorta cada cruce de
`INFRASTRUCTURE_MIN_RUN_M` o más seguidos de suelo de infraestructuras del planeamiento: no es
un motivo de trozo, sino un recorte propio cuyos km se suman a lo retirado por #416.

Desde #904 (ADR 0160) los km van por eje (`KmInterval`): lo retirado en un ramal solo recorta
los tramos de ese ramal, nunca los del principal en los mismos km.

Puro y determinista: solo stdlib y `domain`. Sin red ni LLM. Ningún motivo lleva un id.
"""

import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from types import MappingProxyType
from typing import Final, Literal

from parcel_intel.domain.built_zone import (
    BUILT_ZONE_DISTANCE_M,
    BUILT_ZONE_METHOD,
    BUILT_ZONE_MIN_RUN_M,
    MunicipalBuiltZoneReport,
    StretchBuiltZone,
)
from parcel_intel.domain.geometry import Geometry, Line, MultiLineGeometry, TrailShape
from parcel_intel.domain.indicio_pieces import indicio_pieces
from parcel_intel.domain.indicio_stretches import (
    STRETCH_MAX_JUMP_M,
    STRETCH_MERGE_GAP_M,
    STRETCH_METHOD,
    STRETCH_MIN_LENGTH_M,
    STRETCH_STEP_M,
    IndicioStretch,
    IndicioStretches,
    KmInterval,
    line_between,
    stretch_id,
    stretches_unpublished,
)
from parcel_intel.domain.planning_stretch import (
    INFRASTRUCTURE_COMPARISON,
    INFRASTRUCTURE_DETAIL_CLASSES,
    PLANNING_STRETCH_METHOD,
    MunicipalPlanningStretchReport,
    PlanningContextCategory,
    StretchPlanning,
)
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.strip_axis import axis_key

WITHDRAWAL_METHOD: Final = "retirada_trozos@2"
"""`@2` (#706, ADR 0130): suma los cruces con suelo de infraestructuras."""

WithdrawalReason = Literal[
    "parcelacion_catalogada", "zona_edificada", "suelo_urbano", "suelo_urbanizable"
]
WITHDRAWAL_REASONS: Final[tuple[WithdrawalReason, ...]] = (
    "parcelacion_catalogada",
    "zona_edificada",
    "suelo_urbano",
    "suelo_urbanizable",
)
"""Orden de prioridad (un trozo con varios motivos cuenta por el primero) y de los recuentos."""

WITHDRAWN_CATEGORIES: Final[Mapping[PlanningContextCategory, WithdrawalReason]] = MappingProxyType(
    {
        PlanningContextCategory.PARCELACION_CATALOGADA: "parcelacion_catalogada",
        PlanningContextCategory.SUELO_URBANO: "suelo_urbano",
        PlanningContextCategory.SUELO_URBANIZABLE_SECTORIZADO: "suelo_urbanizable",
        PlanningContextCategory.SUELO_URBANIZABLE_SIN_PRECISAR: "suelo_urbanizable",
    }
)
"""Categorías predominantes que retiran un trozo (CA1 de #416; decisión del fundador del
2026-12-02: el urbanizable sin precisar se retira y el no sectorizado no)."""

WITHDRAWAL_SLIVER_M: Final = 25.0
"""Una parte de tramo más corta que esto (estricto) que toca lo retirado también se retira
(residuo, CA12). Igual a `STRETCH_MERGE_GAP_M`; valor inicial no validado."""
INFRASTRUCTURE_MIN_RUN_M: Final = 25.0
"""Un cruce con suelo de infraestructuras cuenta si mide esto o más seguidos (#706, CA2, CA3);
valor inicial no validado."""
WITHDRAWAL_THRESHOLDS_NOTE: Final = "valores iniciales no validados"
WITHDRAWAL_POLICY: Final = (
    "Un trozo de indicio no se publica si está en zona edificada (construcciones a menos de"
    " la distancia indicada a lo largo de la longitud mínima indicada) o si la categoría de"
    " planeamiento que ocupa la mayor parte de su longitud es parcelación catalogada, suelo"
    " urbano o suelo urbanizable sectorizado o sin precisar. Si a un trozo le falta una de las"
    " dos señales, esa señal no lo retira. El indicio completo se conserva para la revisión"
    " interna. Tampoco se publica la parte de un trozo que cruza 25 m o más seguidos de suelo"
    " clasificado por el planeamiento como suelo no urbanizable protegido de infraestructuras;"
    " esa parte se conserva para la revisión interna."
)
INFRASTRUCTURE_RULE: Final = (
    "se retira la parte de un trozo publicado que cruza la longitud mínima indicada o más"
    " seguidos de suelo de infraestructuras del planeamiento"
)
INFRASTRUCTURE_CATEGORY: Final = PlanningContextCategory.NO_URBANIZABLE.value


def infrastructure_rule() -> dict[str, object]:
    """Regla de infraestructura del bloque `retirada` (#706, CA7): sin la nota interna."""
    return {
        "regla": INFRASTRUCTURE_RULE,
        "clases_planeamiento": list(INFRASTRUCTURE_DETAIL_CLASSES),
        "categoria": INFRASTRUCTURE_CATEGORY,
        "comparacion": INFRASTRUCTURE_COMPARISON,
    }


_KM_TOLERANCE = 0.005
_LENGTH_TOLERANCE_M = 0.01
_DECIMALS = 2

# --- Motivos fijos de CA14, sin ids; mandan a regenerar la señal. ---------------------------
BUILT_ZONE_MISSING = "sin fichero de zona edificada; ejecuta zona-edificada"
BUILT_ZONE_INVALID = "fichero de zona edificada no válido; vuelve a ejecutar zona-edificada"
BUILT_ZONE_OTHER_METHOD = (
    "fichero de zona edificada de otro método; vuelve a ejecutar zona-edificada"
)
BUILT_ZONE_MISMATCH = (
    "el fichero de zona edificada no corresponde al informe; vuelve a ejecutar zona-edificada"
)
PLANNING_STRETCH_MISSING = "sin fichero de planeamiento por trozo; ejecuta planeamiento-trozos"
PLANNING_STRETCH_INVALID = (
    "fichero de planeamiento por trozo no válido; vuelve a ejecutar planeamiento-trozos"
)
PLANNING_STRETCH_OTHER_METHOD = (
    "fichero de planeamiento por trozo de otro método; vuelve a ejecutar planeamiento-trozos"
)
PLANNING_STRETCH_MISMATCH = (
    "el fichero de planeamiento por trozo no corresponde al informe; vuelve a ejecutar"
    " planeamiento-trozos"
)
PLANNING_LAYER_CHANGED = (
    "la capa de planeamiento ha cambiado desde planeamiento-trozos; vuelve a ejecutar"
    " planeamiento-trozos"
)


class SignalFileMismatchError(ValueError):
    """Fichero de señal ausente, caducado o incoherente. `reason` es fijo, sin ids."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class PieceWithdrawal:
    piece_index: int
    length_m: float
    reason: WithdrawalReason | None  # None: se publica
    built_zone_missing: bool  # zona edificada sin_datos
    planning_missing: bool  # planeamiento sin_datos
    infrastructure_inside: tuple[tuple[float, float], ...] = ()
    """`StretchPlanning.infrastructure` si el trozo se publica (reason None) y el planeamiento
    está calculado; `()` si lo retira #416 (CA4) o si es sin_datos (#706)."""


@dataclass(frozen=True)
class InfrastructureCrossing:
    """Un cruce con suelo de infraestructuras que se recorta (#706)."""

    piece_index: int
    along: tuple[tuple[float, float], ...]  # 1 intervalo, o 2 si cruza el arranque de un anillo
    length_m: float  # suma de `along`, >= INFRASTRUCTURE_MIN_RUN_M
    km: tuple[KmInterval, ...]  # sobre los ejes de la vía (con eje); () sin eje


@dataclass(frozen=True)
class IndicioWithdrawal:
    record_id: str
    pieces: tuple[PieceWithdrawal, ...]  # uno por trozo, por k
    crossings: tuple[InfrastructureCrossing, ...] = ()  # los que se aplican (#706)
    crossings_unmapped: int = 0  # con eje y sin km (CA13 de #706)

    @property
    def affects_publication(self) -> bool:
        """¿Cambia lo publicado? Algún trozo retirado o algún cruce que se recorta."""
        return self.any_withdrawn or bool(self.crossings)

    def withdrawn(self) -> frozenset[int]:
        return frozenset(p.piece_index for p in self.pieces if p.reason is not None)

    @property
    def any_withdrawn(self) -> bool:
        return any(p.reason is not None for p in self.pieces)

    @property
    def all_withdrawn(self) -> bool:
        return bool(self.pieces) and all(p.reason is not None for p in self.pieces)


def piece_withdrawal(built: StretchBuiltZone, planning: StretchPlanning) -> PieceWithdrawal:
    """Decisión de un trozo (CA1, CA4). `sin_datos` en una señal no retira por esa señal. El
    motivo es el primero en `WITHDRAWAL_REASONS`."""
    if built.record_id != planning.record_id or built.piece_index != planning.piece_index:
        raise ValueError("piece_withdrawal: las dos señales son de trozos distintos")
    category = planning.predominant if planning.status == "calculado" else None
    by_planning = WITHDRAWN_CATEGORIES.get(category) if category is not None else None
    found: set[WithdrawalReason] = set()
    if by_planning is not None:
        found.add(by_planning)
    if built.assessment.mark == "si":
        found.add("zona_edificada")
    reason = next((r for r in WITHDRAWAL_REASONS if r in found), None)
    return PieceWithdrawal(
        piece_index=built.piece_index,
        length_m=built.assessment.length_m,
        reason=reason,
        built_zone_missing=built.assessment.mark == "sin_datos",
        planning_missing=planning.status == "sin_datos",
        infrastructure_inside=(
            planning.infrastructure if reason is None and planning.status == "calculado" else ()
        ),
    )


# --- Coherencia de los ficheros de señal (CA14). ---------------------------------------------


def _check_pieces(
    found: Iterable[tuple[str, int, float]],
    expected: Sequence[tuple[str, tuple[float, ...]]],
    mismatch: str,
) -> None:
    """Cada indicio publicado está con todos sus trozos, en orden y con la misma longitud a
    0,01 m. Las entradas sobrantes del fichero se ignoran."""
    by_record: dict[str, list[tuple[int, float]]] = {}
    for record_id, piece_index, length in found:
        by_record.setdefault(record_id, []).append((piece_index, length))
    for record_id, lengths in expected:
        pieces = by_record.get(record_id)
        if pieces is None or [k for k, _ in pieces] != list(range(len(lengths))):
            raise SignalFileMismatchError(mismatch)
        for (_, length), wanted in zip(pieces, lengths, strict=True):
            if abs(length - wanted) > _LENGTH_TOLERANCE_M + 1e-9:
                raise SignalFileMismatchError(mismatch)


def check_built_zone_file(
    built: MunicipalBuiltZoneReport | None,
    municipality_code: str,
    criterion_id: str,
    expected: Sequence[tuple[str, tuple[float, ...]]],
) -> MunicipalBuiltZoneReport:
    if built is None:
        raise SignalFileMismatchError(BUILT_ZONE_MISSING)
    if built.method != BUILT_ZONE_METHOD:
        raise SignalFileMismatchError(BUILT_ZONE_OTHER_METHOD)
    if (
        built.municipality_code != municipality_code
        or built.discrepancy_criterion_id != criterion_id
    ):
        raise SignalFileMismatchError(BUILT_ZONE_MISMATCH)
    _check_pieces(
        ((s.record_id, s.piece_index, s.assessment.length_m) for s in built.stretches),
        expected,
        BUILT_ZONE_MISMATCH,
    )
    return built


def check_planning_stretch_file(
    planning: MunicipalPlanningStretchReport | None,
    layer_sha256: str | None,
    municipality_code: str,
    criterion_id: str,
    expected: Sequence[tuple[str, tuple[float, ...]]],
) -> MunicipalPlanningStretchReport:
    if planning is None:
        raise SignalFileMismatchError(PLANNING_STRETCH_MISSING)
    if planning.method != PLANNING_STRETCH_METHOD:
        raise SignalFileMismatchError(PLANNING_STRETCH_OTHER_METHOD)
    if (
        planning.municipality_code != municipality_code
        or planning.discrepancy_criterion_id != criterion_id
    ):
        raise SignalFileMismatchError(PLANNING_STRETCH_MISMATCH)
    if planning.layer_sha256 != layer_sha256:
        raise SignalFileMismatchError(PLANNING_LAYER_CHANGED)
    _check_pieces(
        ((s.record_id, s.piece_index, s.length_m) for s in planning.stretches),
        expected,
        PLANNING_STRETCH_MISMATCH,
    )
    return planning


def check_signal_files(
    built: MunicipalBuiltZoneReport | None,
    planning: MunicipalPlanningStretchReport | None,
    layer_sha256: str | None,
    municipality_code: str,
    criterion_id: str,
    expected: Sequence[tuple[str, tuple[float, ...]]],
) -> None:
    """CA14: los dos ficheros son los del informe interno de hoy. `expected` = (record_id,
    longitud de cada trozo de `indicio_pieces(zona interna)`) de cada indicio publicado.
    Primero la zona edificada, después el planeamiento por trozo."""
    check_built_zone_file(built, municipality_code, criterion_id, expected)
    check_planning_stretch_file(planning, layer_sha256, municipality_code, criterion_id, expected)


def decide_withdrawals(
    built: MunicipalBuiltZoneReport,
    planning: MunicipalPlanningStretchReport,
    expected: Sequence[tuple[str, tuple[float, ...]]],
) -> dict[str, IndicioWithdrawal]:
    """Decisión de cada trozo de cada indicio publicado. Precondición: `check_signal_files`."""
    built_by = {(s.record_id, s.piece_index): s for s in built.stretches}
    planning_by = {(s.record_id, s.piece_index): s for s in planning.stretches}
    return {
        record_id: IndicioWithdrawal(
            record_id,
            tuple(
                piece_withdrawal(built_by[(record_id, k)], planning_by[(record_id, k)])
                for k in range(len(lengths))
            ),
        )
        for record_id, lengths in expected
    }


# --- Recorte de lo publicado (CA2, CA10–CA13). -----------------------------------------------


@dataclass(frozen=True)
class RemainingStretch:
    stretch: IndicioStretch  # el que se publica: intacto o cortado (ti- recalculado)
    original: IndicioStretch | None  # el de #458 si se cortó; None si intacto


@dataclass(frozen=True)
class _Cut:
    remaining: tuple[RemainingStretch, ...]
    stretches_cut: int
    stretches_withdrawn: int
    slivers: int


def _merge(intervals: Iterable[tuple[float, float]]) -> list[tuple[float, float]]:
    """Unión fundida con huecos <= `STRETCH_MERGE_GAP_M` (inclusivo), como #458."""
    groups: list[list[float]] = []
    for start, end in sorted(intervals):
        if groups and start <= groups[-1][1] + STRETCH_MERGE_GAP_M:
            groups[-1][1] = max(groups[-1][1], end)
        else:
            groups.append([start, end])
    return [(a, b) for a, b in groups]


def _subtract(
    parts: Iterable[tuple[float, float]], removed: Sequence[tuple[float, float]]
) -> list[tuple[float, float]]:
    result = list(parts)
    for r0, r1 in removed:
        following: list[tuple[float, float]] = []
        for start, end in result:
            if r1 <= start or r0 >= end:
                following.append((start, end))
                continue
            if start < r0:
                following.append((start, r0))
            if r1 < end:
                following.append((r1, end))
        result = following
    return result


def _touches(start: float, end: float, intervals: Sequence[tuple[float, float]]) -> bool:
    """Intervalos cerrados: comparten al menos un punto (a 0,005 km de tolerancia)."""
    return any(r0 <= end + _KM_TOLERANCE and r1 >= start - _KM_TOLERANCE for r0, r1 in intervals)


def _round(value: float) -> float:
    return round(value, _DECIMALS) + 0.0


def _on_axis(intervals: Iterable[KmInterval], axis: int) -> list[tuple[float, float]]:
    """Los (inicio, fin) de los intervalos de un eje (ADR 0160): nunca se mezclan ejes."""
    return [(i.start, i.end) for i in intervals if i.axis == axis]


def _merge_axes(intervals: Iterable[KmInterval]) -> list[KmInterval]:
    """`_merge` dentro de cada eje, por (eje, inicio)."""
    items = list(intervals)
    return [
        KmInterval(axis, a, b)
        for axis in sorted({i.axis for i in items})
        for a, b in _merge(_on_axis(items, axis))
    ]


# --- Cruces con suelo de infraestructuras (#706, ADR 0130). ---------------------------------

_RUN_GAP_M = 0.01
"""Dos intervalos a esta distancia o menos son la misma racha (redondeo a 0,01 m)."""


def infrastructure_runs(
    intervals: Sequence[tuple[float, float]], length_m: float, loop: bool
) -> tuple[tuple[tuple[float, float], ...], ...]:
    """Rachas de `INFRASTRUCTURE_MIN_RUN_M` o más. Dos intervalos a 0,01 m o menos son la
    misma racha; con `loop` (zona `Geometry`: el trozo es un anillo, ADR 0084 §4) el que toca 0
    y el que toca `length_m` (a 0,01 m) también (CA12). Sin cadenas entre trozos: un cruce
    partido en el límite de dos trozos se mide por trozo (sesgo hacia publicar)."""
    groups: list[list[float]] = []
    for start, end in sorted(intervals):
        if not end > start:
            continue
        if groups and start <= groups[-1][1] + _RUN_GAP_M:
            groups[-1][1] = max(groups[-1][1], end)
        else:
            groups.append([start, end])
    runs: list[list[tuple[float, float]]] = [[(a, b)] for a, b in groups]
    if (
        loop
        and len(runs) > 1
        and runs[0][0][0] <= _RUN_GAP_M
        and runs[-1][0][1] >= length_m - _RUN_GAP_M
    ):
        runs = [[runs[0][0], runs[-1][0]], *runs[1:-1]]
    return tuple(
        tuple(run)
        for run in runs
        if math.fsum(b - a for a, b in run) >= INFRASTRUCTURE_MIN_RUN_M - 1e-9
    )


def _sample(line: Line) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Cada segmento en ceil(L / `STRETCH_STEP_M`) piezas iguales (como #458)."""
    found: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for a, b in zip(line, line[1:], strict=False):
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


def _within(km: float, window: Sequence[tuple[float, float]]) -> bool:
    return any(a - _KM_TOLERANCE <= km <= b + _KM_TOLERANCE for a, b in window)


def _project(
    point: tuple[float, float],
    stretches: Sequence[IndicioStretch],
    window: Sequence[KmInterval],
) -> tuple[int, float] | None:
    """(eje, km) de la proyección más cercana del punto sobre las líneas de los tramos, entre
    las que caen dentro de la ventana del mismo eje; empate de distancia, el menor (eje, km).
    None si ninguna."""
    x, y = point
    best: tuple[float, int, float] | None = None
    for stretch in stretches:
        axis_window = _on_axis(window, stretch.axis)
        offset = stretch.km_start
        for a, b in zip(stretch.line, stretch.line[1:], strict=False):
            dx, dy = b[0] - a[0], b[1] - a[1]
            span = math.hypot(dx, dy)
            t = 0.0
            if span > 0.0:
                t = max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / (span * span)))
            km = offset + t * span
            offset += span
            if not _within(km, axis_window):
                continue
            distance = math.hypot(x - (a[0] + t * dx), y - (a[1] + t * dy))
            if best is None or (distance, stretch.axis, km) < best:
                best = (distance, stretch.axis, km)
    return (best[1], best[2]) if best is not None else None


def crossing_km_intervals(
    entry: IndicioStretches,
    piece_index: int,
    piece: Line,
    along: Sequence[tuple[float, float]],
) -> tuple[KmInterval, ...]:
    """Km de los ejes de un cruce (CA13). Ventana W = los `km_intervals` del trozo (#729); sin
    ventana, (). Cada intervalo de `along` se toma con `line_between` y se trocea cada
    `STRETCH_STEP_M`; cada punto se proyecta sobre las líneas de los tramos del indicio que
    tocan W y se queda la proyección más cercana con km dentro de W (empate: el menor km). Se
    descartan las piezas cuyo salto de km pasa de `STRETCH_MAX_JUMP_M` (como #458). Unión
    fundida a `STRETCH_MERGE_GAP_M`, recortada a W y a 0,01; vacía → (). Todo por eje
    (#904): una pieza con los extremos en ejes distintos no aporta."""
    window = next((p.km_intervals for p in entry.pieces if p.piece_index == piece_index), ())
    if not window or len(piece) < 2:
        return ()
    candidates = [
        s for s in entry.stretches if _touches(s.km_start, s.km_end, _on_axis(window, s.axis))
    ]
    if not candidates:
        return ()
    found: list[KmInterval] = []
    cache: dict[tuple[float, float], tuple[int, float] | None] = {}

    def project(point: tuple[float, float]) -> tuple[int, float] | None:
        if point not in cache:
            cache[point] = _project(point, candidates, window)
        return cache[point]

    for start, end in along:
        if not end > start:
            continue
        for a, b in _sample(line_between(piece, start, end)):
            at_a, at_b = project(a), project(b)
            if at_a is None or at_b is None or at_a[0] != at_b[0]:
                continue
            (axis, km_a), (_, km_b) = at_a, at_b
            if abs(km_b - km_a) > STRETCH_MAX_JUMP_M:
                continue
            found.append(KmInterval(axis, min(km_a, km_b), max(km_a, km_b)))
    result: list[KmInterval] = []
    for merged in _merge_axes(found):
        for w0, w1 in _on_axis(window, merged.axis):
            km_start, km_end = _round(max(merged.start, w0)), _round(min(merged.end, w1))
            if km_start < km_end:
                result.append(KmInterval(merged.axis, km_start, km_end))
    return tuple(sorted(result))


def resolve_crossings(
    withdrawal: IndicioWithdrawal, entry: IndicioStretches, zone: TrailShape
) -> IndicioWithdrawal:
    """Cruces de un indicio (#706): `infrastructure_runs` (loop si la zona es `Geometry`) en
    cada trozo con `infrastructure_inside` y, con eje, sus km (`crossing_km_intervals`). Un
    cruce con eje y sin km no se aplica: suma a `crossings_unmapped` (CA13). Sin rachas,
    devuelve el MISMO objeto (CA5)."""
    loop = isinstance(zone, Geometry)
    found: list[InfrastructureCrossing] = []
    unmapped = 0
    pieces: tuple[Line, ...] | None = None
    for piece in withdrawal.pieces:
        if not piece.infrastructure_inside:
            continue
        for run in infrastructure_runs(piece.infrastructure_inside, piece.length_m, loop):
            km: tuple[KmInterval, ...] = ()
            if entry.stretches:
                if pieces is None:
                    pieces = indicio_pieces(zone)
                km = crossing_km_intervals(entry, piece.piece_index, pieces[piece.piece_index], run)
                if not km:
                    unmapped += 1
                    continue
            found.append(
                InfrastructureCrossing(
                    piece_index=piece.piece_index,
                    along=run,
                    length_m=_round(math.fsum(b - a for a, b in run)),
                    km=km,
                )
            )
    if not found and not unmapped:
        return withdrawal
    return replace(withdrawal, crossings=tuple(found), crossings_unmapped=unmapped)


def _cut(entry: IndicioStretches, withdrawal: IndicioWithdrawal | None) -> _Cut:
    intact = tuple(RemainingStretch(s, None) for s in entry.stretches)
    if withdrawal is None or not withdrawal.affects_publication or not entry.stretches:
        return _Cut(intact, 0, 0, 0)
    if entry.route_id is None:
        raise ValueError("un indicio con tramos lleva su vía")
    gone = withdrawal.withdrawn()
    removed_all = _merge_axes(
        [
            *(i for p in entry.pieces if p.piece_index in gone for i in p.km_intervals),
            *(i for crossing in withdrawal.crossings for i in crossing.km),  # #706
        ]
    )
    kept_all = _merge_axes(
        i for p in entry.pieces if p.piece_index not in gone for i in p.km_intervals
    )
    remaining: list[RemainingStretch] = []
    cut = withdrawn = slivers = 0
    for stretch in entry.stretches:
        a, b = stretch.km_start, stretch.km_end
        removed = _on_axis(removed_all, stretch.axis)  # #904: solo lo de su eje
        kept = _on_axis(kept_all, stretch.axis)
        if not _touches(a, b, removed):
            remaining.append(RemainingStretch(stretch, None))
            continue
        clipped = [(max(s, a), min(e, b)) for s, e in kept if min(e, b) > max(s, a)]
        parts: list[RemainingStretch] = []
        for start, end in _subtract(clipped, removed):
            km_start, km_end = _round(start), _round(end)
            if not km_start < km_end:
                continue
            length = _round(km_end - km_start)
            if length < WITHDRAWAL_SLIVER_M and _touches(km_start, km_end, removed):
                slivers += 1
                continue
            parts.append(
                RemainingStretch(
                    IndicioStretch(
                        stretch_id=stretch_id(
                            entry.record_id,
                            axis_key(entry.route_id, stretch.axis),
                            km_start,
                            km_end,
                        ),
                        km_start=km_start,
                        km_end=km_end,
                        length_m=length,
                        too_short=length < STRETCH_MIN_LENGTH_M,
                        municipality_code=stretch.municipality_code,
                        route_municipalities=stretch.route_municipalities,
                        line=line_between(stretch.line, km_start - a, km_end - a),
                        share_in_municipality=stretch.share_in_municipality,
                        axis=stretch.axis,
                    ),
                    stretch,
                )
            )
        if parts:
            cut += 1
        else:
            withdrawn += 1
        remaining.extend(parts)
    return _Cut(tuple(remaining), cut, withdrawn, slivers)


def remaining_stretches(
    entry: IndicioStretches, withdrawal: IndicioWithdrawal | None
) -> tuple[RemainingStretch, ...]:
    """Tramos publicados de un indicio con eje (ADR 0128 §2). R = unión de los intervalos de
    km de los trozos retirados, fundida a `STRETCH_MERGE_GAP_M`; K, lo mismo con los que
    quedan. Un tramo que no toca R (intervalos cerrados) sale intacto, el mismo objeto
    (CA13). Uno que lo toca se parte en (K ∩ tramo) − R, sin las partes de menos de
    `WITHDRAWAL_SLIVER_M` que tocan R (CA12) ni las de longitud nula a 0,01 m (CA10). Desde
    #706, R suma los km de los cruces con suelo de infraestructuras."""
    return _cut(entry, withdrawal).remaining


def _piece_parts(
    length_m: float, along: Sequence[tuple[float, float]]
) -> list[tuple[float, float]]:
    """Partes de un trozo sin eje que quedan tras sus cruces (#706, CA14): el complemento de
    `along` en [0, longitud], sin las de menos de `WITHDRAWAL_SLIVER_M` que tocan un cruce ni
    las de longitud 0 a 0,01 m."""
    parts: list[tuple[float, float]] = []
    for start, end in _subtract([(0.0, length_m)], sorted(along)):
        a, b = _round(start), _round(end)
        if not a < b:
            continue
        if b - a < WITHDRAWAL_SLIVER_M and _touches(a, b, along):
            continue
        parts.append((a, b))
    return parts


def _kept_pieces(
    withdrawal: IndicioWithdrawal,
) -> list[tuple[int, list[tuple[float, float]] | None]]:
    """Por trozo que se publica, None si sale entero o sus partes tras los cruces (sin eje)."""
    gone = withdrawal.withdrawn()
    along: dict[int, list[tuple[float, float]]] = {}
    for crossing in withdrawal.crossings:
        along.setdefault(crossing.piece_index, []).extend(crossing.along)
    found: list[tuple[int, list[tuple[float, float]] | None]] = []
    for piece in withdrawal.pieces:
        if piece.piece_index in gone:
            continue
        cuts = along.get(piece.piece_index)
        found.append((piece.piece_index, _piece_parts(piece.length_m, cuts) if cuts else None))
    return found


def remaining_shape(zone: TrailShape, withdrawal: IndicioWithdrawal | None) -> TrailShape | None:
    """Geometría publicada de un indicio sin eje (CA11): `zone` tal cual si no se retira nada;
    la MultiLineString de los trozos que quedan si se retira alguno; None si ninguno. Desde
    #706, un trozo con cruces se parte con `line_between` en lo que queda (CA14)."""
    if withdrawal is None or not withdrawal.affects_publication:
        return zone
    pieces = indicio_pieces(zone)
    kept: list[Line] = []
    for k, parts in _kept_pieces(withdrawal):
        if parts is None:
            kept.append(pieces[k])
        else:
            kept.extend(line_between(pieces[k], a, b) for a, b in parts)
    if not kept:
        return None
    return MultiLineGeometry(tuple(kept), zone.srid)


def indicio_kept(entry: IndicioStretches, withdrawal: IndicioWithdrawal | None) -> bool:
    """¿Sale alguna feature del indicio? Con eje, si queda algún tramo; sin eje, si queda
    algún trozo o alguna parte de un trozo con cruces (CA3; #706, CA14). Un indicio sin tramos
    en su municipio (#793) o sin tramos significativos (#843) no sale nunca."""
    if stretches_unpublished(entry):
        return False
    if withdrawal is None or not withdrawal.affects_publication:
        return True
    if entry.stretches:
        return bool(remaining_stretches(entry, withdrawal))
    return any(parts is None or parts for _, parts in _kept_pieces(withdrawal))


def measured_selection(
    zone: TrailShape, withdrawal: IndicioWithdrawal | None
) -> MultiLineGeometry | None:
    """Lo que mide la tabla de convergencia de un indicio recortado (CA2): los trozos que
    quedan. None si no se retira nada (la tabla sale como antes, CA13)."""
    if withdrawal is None or not withdrawal.affects_publication:
        return None
    shape = remaining_shape(zone, withdrawal)
    return shape if isinstance(shape, MultiLineGeometry) else None


# --- Procedencia y recuentos (CA3, CA4, CA6). -------------------------------------------------


@dataclass(frozen=True)
class WithdrawalSources:
    """Procedencia agregada de las dos señales, sin URLs de teselas ni ids."""

    built_zone_method: str
    planning_method: str
    built_zone_sources: tuple[tuple[str, str], ...]  # (origen, licencia) distintos, ordenados
    built_zone_retrieved: tuple[date, date] | None  # fecha de descarga mínima y máxima
    planning_provenance: Provenance | None
    planning_sha256: str | None


def withdrawal_sources(
    built: MunicipalBuiltZoneReport, planning: MunicipalPlanningStretchReport
) -> WithdrawalSources:
    provenance = built.construction_provenance
    dates = [p.retrieved_at for p in provenance]
    return WithdrawalSources(
        built_zone_method=built.method,
        planning_method=planning.method,
        built_zone_sources=tuple(sorted({(p.source, p.license or "") for p in provenance})),
        built_zone_retrieved=(min(dates), max(dates)) if dates else None,
        planning_provenance=planning.layer_provenance,
        planning_sha256=planning.layer_sha256,
    )


@dataclass(frozen=True)
class WithdrawalNotes:
    """Bloque `retirada` del `.procedencia.json` y resumen de la CLI; sin ids."""

    indicios_withdrawn: int
    indicios_cut: int
    stretches_cut: int
    stretches_withdrawn: int
    slivers_withdrawn: int
    pieces_by_reason: tuple[tuple[WithdrawalReason, int], ...]
    metres_by_reason: tuple[tuple[WithdrawalReason, int], ...]  # longitud de los trozos, entera
    pieces_missing: tuple[tuple[str, int], ...]  # ("zona_edificada"|"planeamiento", n)
    by_route: tuple[tuple[str, tuple[WithdrawalReason, ...]], ...]  # interno; lo publica #730
    sources: WithdrawalSources
    infrastructure_crossings: int = 0  # cruces que recortan algo fuera de lo de #416 (#706)
    infrastructure_metres: int = 0  # metros recortados por infraestructura, fuera de #416
    infrastructure_unmapped: int = 0  # cruces con eje sin proyección (CA13 de #706)
    infrastructure_routes: tuple[str, ...] = ()
    """Vías con un cruce que recorta algo (#751); interno, ordenadas, sin repetir."""


def withdrawal_thresholds() -> dict[str, float]:
    """Umbrales del bloque `retirada` (ADR 0084 §6 y ADR 0128)."""
    return {
        "zona_edificada_distancia_m": BUILT_ZONE_DISTANCE_M,
        "zona_edificada_longitud_minima_m": BUILT_ZONE_MIN_RUN_M,
        "residuo_m": WITHDRAWAL_SLIVER_M,
        "hueco_fusion_m": STRETCH_MERGE_GAP_M,
        "infraestructura_longitud_minima_m": INFRASTRUCTURE_MIN_RUN_M,
    }


def withdrawal_notes(
    withdrawals: Mapping[str, IndicioWithdrawal],
    entries: Mapping[str, IndicioStretches],
    sources: WithdrawalSources,
) -> WithdrawalNotes:
    """Recuentos de un municipio, en el orden de `withdrawals`."""
    indicios_withdrawn = indicios_cut = stretches_cut = stretches_withdrawn = slivers = 0
    pieces: Counter[WithdrawalReason] = Counter()
    metres: dict[WithdrawalReason, list[float]] = {r: [] for r in WITHDRAWAL_REASONS}
    missing_built = missing_planning = 0
    crossings = unmapped = 0
    crossing_metres: list[float] = []
    routes: dict[str, set[WithdrawalReason]] = {}
    infra_routes: set[str] = set()
    for record_id, withdrawal in withdrawals.items():
        entry = entries[record_id]
        for piece in withdrawal.pieces:
            missing_built += piece.built_zone_missing
            missing_planning += piece.planning_missing
            if piece.reason is not None:
                pieces[piece.reason] += 1
                metres[piece.reason].append(piece.length_m)
                if entry.route_id is not None:
                    routes.setdefault(entry.route_id, set()).add(piece.reason)
        unmapped += withdrawal.crossings_unmapped
        if not withdrawal.affects_publication:
            continue
        count, length = _crossing_counts(withdrawal, entry)
        if count > 0 and entry.route_id is not None:
            infra_routes.add(entry.route_id)
        crossings += count
        crossing_metres.append(length)
        cut = _cut(entry, withdrawal)
        stretches_cut += cut.stretches_cut
        stretches_withdrawn += cut.stretches_withdrawn
        slivers += cut.slivers
        if indicio_kept(entry, withdrawal):
            indicios_cut += 1
        else:
            indicios_withdrawn += 1
    return WithdrawalNotes(
        indicios_withdrawn=indicios_withdrawn,
        indicios_cut=indicios_cut,
        stretches_cut=stretches_cut,
        stretches_withdrawn=stretches_withdrawn,
        slivers_withdrawn=slivers,
        pieces_by_reason=tuple((r, pieces[r]) for r in WITHDRAWAL_REASONS),
        metres_by_reason=tuple(
            (r, math.floor(math.fsum(metres[r]) + 0.5)) for r in WITHDRAWAL_REASONS
        ),
        pieces_missing=(("zona_edificada", missing_built), ("planeamiento", missing_planning)),
        by_route=tuple(
            (route, tuple(r for r in WITHDRAWAL_REASONS if r in reasons))
            for route, reasons in sorted(routes.items())
        ),
        sources=sources,
        infrastructure_crossings=crossings,
        infrastructure_metres=math.floor(math.fsum(crossing_metres) + 0.5),
        infrastructure_unmapped=unmapped,
        infrastructure_routes=tuple(sorted(infra_routes)),
    )


def _crossing_counts(withdrawal: IndicioWithdrawal, entry: IndicioStretches) -> tuple[int, float]:
    """Cruces que recortan algo que #416 no retira ya y sus metros (CA4 de #706). Con eje: los
    km de cada cruce menos R de #416; los metros, de la unión exacta (sin fundir). Sin eje:
    todos los cruces (están en trozos que se publican) y la suma de sus longitudes."""
    if not withdrawal.crossings:
        return 0, 0.0
    if not entry.stretches:
        return len(withdrawal.crossings), math.fsum(c.length_m for c in withdrawal.crossings)
    gone = withdrawal.withdrawn()
    removed = _merge_axes(i for p in entry.pieces if p.piece_index in gone for i in p.km_intervals)

    def rest_of(intervals: Sequence[KmInterval]) -> list[tuple[float, float]]:
        """Lo que queda de `intervals` tras R, eje por eje (#904)."""
        return [
            part
            for axis in sorted({i.axis for i in intervals})
            for part in _subtract(_on_axis(intervals, axis), _on_axis(removed, axis))
        ]

    count = sum(1 for c in withdrawal.crossings if rest_of(c.km))
    union: list[KmInterval] = []
    for interval in sorted(i for c in withdrawal.crossings for i in c.km):
        last = union[-1] if union else None
        if last is not None and last.axis == interval.axis and interval.start <= last.end:
            union[-1] = KmInterval(last.axis, last.start, max(last.end, interval.end))
        else:
            union.append(interval)
    return count, math.fsum(b - a for a, b in rest_of(union))


SIGNAL_METHODS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "zona_edificada": BUILT_ZONE_METHOD,
        "planeamiento": PLANNING_STRETCH_METHOD,
        "tramos": STRETCH_METHOD,
    }
)
"""Métodos vigentes de las señales y de los tramos que usa la retirada."""

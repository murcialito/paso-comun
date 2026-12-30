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

Desde #844 (ADR 0150) se suman también los cruces con la red asfaltada del IGN: la isleta de
una glorieta y el cruce corto de un trozo (`red_ign_trozo@1`). Sobre un tramo con eje solo se
aplican si dejan el tramo vacío; un cruce parcial no cambia nada. Sin eje, se parte el trozo.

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
    STRETCH_DISCARD_BELOW_M,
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
from parcel_intel.domain.road_crossing import (
    ROAD_CROSSING_METHOD,
    MunicipalRoadCrossingReport,
    StretchRoadCrossing,
    road_crossing_thresholds,
)
from parcel_intel.domain.strip_axis import axis_key

WITHDRAWAL_METHOD: Final = "retirada_trozos@4"
"""`@2` (#706, ADR 0130): suma los cruces con suelo de infraestructuras. `@3` (#844, ADR 0150):
suma los cruces con la red asfaltada del IGN. `@4` (#1007, enmienda al ADR 0149): descarta las
partes de menos de 10 m."""
CrossingOrigin = Literal["planeamiento", "red_ign"]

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
ROAD_ISLAND_MIN_RUN_M: Final = 5.0
"""Una racha de isleta de la red del IGN cuenta si mide esto o más seguidos; un trozo entero
(cruce corto) pasa siempre. Valor inicial no validado."""
WITHDRAWAL_THRESHOLDS_NOTE: Final = "valores iniciales no validados"
WITHDRAWAL_POLICY: Final = (
    "Un trozo de tramo por comprobar no se publica si está en zona edificada (construcciones a"
    " menos de"
    " la distancia indicada a lo largo de la longitud mínima indicada) o si la categoría de"
    " planeamiento que ocupa la mayor parte de su longitud es parcelación catalogada, suelo"
    " urbano o suelo urbanizable sectorizado o sin precisar. Si a un trozo le falta una de las"
    " dos señales, esa señal no lo retira. El trazado completo se conserva para la revisión"
    " interna. Tampoco se publica la parte de un trozo que cruza 25 m o más seguidos de suelo"
    " clasificado por el planeamiento como suelo no urbanizable protegido de infraestructuras;"
    " esa parte se conserva para la revisión interna."
)
INFRASTRUCTURE_RULE: Final = (
    "se retira la parte de un trozo publicado que cruza la longitud mínima indicada o más"
    " seguidos de suelo de infraestructuras del planeamiento"
)
INFRASTRUCTURE_CATEGORY: Final = PlanningContextCategory.NO_URBANIZABLE.value
ROAD_CROSSING_RULE: Final = (
    "se retira la parte de un trozo publicado que cae dentro de la isleta de una glorieta de la"
    " red asfaltada del IGN, o el trozo entero si es un cruce corto con esa red; sobre un tramo"
    " con eje solo cuando deja el tramo vacío"
)


def infrastructure_rule() -> dict[str, object]:
    """Regla de infraestructura del bloque `retirada` (#706, CA7): sin la nota interna."""
    return {
        "regla": INFRASTRUCTURE_RULE,
        "clases_planeamiento": list(INFRASTRUCTURE_DETAIL_CLASSES),
        "categoria": INFRASTRUCTURE_CATEGORY,
        "comparacion": INFRASTRUCTURE_COMPARISON,
    }


def road_crossing_rule() -> dict[str, object]:
    """Regla de la red del IGN del bloque `retirada` (#844): texto técnico, sin ids."""
    return {
        "regla": ROAD_CROSSING_RULE,
        "metodo_senal": ROAD_CROSSING_METHOD,
        "umbrales_senal": road_crossing_thresholds(),
        "racha_minima_m": ROAD_ISLAND_MIN_RUN_M,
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
ROAD_CROSSING_MISSING = "sin fichero de cruces con la red del IGN; ejecuta red-ign-trozos"
ROAD_CROSSING_INVALID = (
    "fichero de cruces con la red del IGN no válido; vuelve a ejecutar red-ign-trozos"
)
ROAD_CROSSING_OTHER_METHOD = (
    "fichero de cruces con la red del IGN de otro método; vuelve a ejecutar red-ign-trozos"
)
ROAD_CROSSING_MISMATCH = (
    "el fichero de cruces con la red del IGN no corresponde al informe; vuelve a ejecutar"
    " red-ign-trozos"
)
ROAD_LAYER_CHANGED = (
    "la capa de red asfaltada ha cambiado desde red-ign-trozos; vuelve a ejecutar red-ign-trozos"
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
    road_inside: tuple[tuple[float, float], ...] = ()
    """Rachas `glorieta` y el trozo entero si `cruce_corto`, solo si el trozo se publica
    (reason None) y la señal está `calculado`; `()` si no (#844)."""


@dataclass(frozen=True)
class InfrastructureCrossing:
    """Un cruce con suelo de infraestructuras que se recorta (#706)."""

    piece_index: int
    along: tuple[tuple[float, float], ...]  # 1 intervalo, o 2 si cruza el arranque de un anillo
    length_m: float  # suma de `along`, >= INFRASTRUCTURE_MIN_RUN_M
    km: tuple[KmInterval, ...]  # sobre los ejes de la vía (con eje); () sin eje
    origin: CrossingOrigin = "planeamiento"


@dataclass(frozen=True)
class IndicioWithdrawal:
    record_id: str
    pieces: tuple[PieceWithdrawal, ...]  # uno por trozo, por k
    crossings: tuple[InfrastructureCrossing, ...] = ()  # los que se aplican (#706)
    crossings_unmapped: int = 0  # con eje y sin km (CA13 de #706)
    road_partial: int = 0  # cruces red_ign con eje que no vacían ningún tramo (#844)
    road_unmapped: int = 0  # cruces red_ign con eje y sin km (#844)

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


def _road_inside(
    road: StretchRoadCrossing | None, length_m: float
) -> tuple[tuple[float, float], ...]:
    if road is None or road.status != "calculado":
        return ()
    found = list(road.island)
    if road.short_crossing:
        found.append((0.0, length_m))
    return tuple(sorted(found))


def piece_withdrawal(
    built: StretchBuiltZone, planning: StretchPlanning, road: StretchRoadCrossing | None = None
) -> PieceWithdrawal:
    """Decisión de un trozo (CA1, CA4). `sin_datos` en una señal no retira por esa señal. El
    motivo es el primero en `WITHDRAWAL_REASONS`. `road` (#844) solo da `road_inside`."""
    if built.record_id != planning.record_id or built.piece_index != planning.piece_index:
        raise ValueError("piece_withdrawal: las dos señales son de trozos distintos")
    if road is not None and (
        road.record_id != built.record_id or road.piece_index != built.piece_index
    ):
        raise ValueError("piece_withdrawal: las señales son de trozos distintos")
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
        road_inside=_road_inside(road, built.assessment.length_m) if reason is None else (),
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


def check_road_crossing_file(
    road: MunicipalRoadCrossingReport | None,
    layer_sha256: str | None,
    municipality_code: str,
    criterion_id: str,
    expected: Sequence[tuple[str, tuple[float, ...]]],
) -> MunicipalRoadCrossingReport:
    """El fichero de `red-ign-trozos` es el del informe interno de hoy y de la capa de hoy
    (#844, CA7)."""
    if road is None:
        raise SignalFileMismatchError(ROAD_CROSSING_MISSING)
    if road.method != ROAD_CROSSING_METHOD:
        raise SignalFileMismatchError(ROAD_CROSSING_OTHER_METHOD)
    if road.municipality_code != municipality_code or road.discrepancy_criterion_id != criterion_id:
        raise SignalFileMismatchError(ROAD_CROSSING_MISMATCH)
    if road.layer_sha256 != layer_sha256:
        raise SignalFileMismatchError(ROAD_LAYER_CHANGED)
    _check_pieces(
        ((s.record_id, s.piece_index, s.length_m) for s in road.stretches),
        expected,
        ROAD_CROSSING_MISMATCH,
    )
    return road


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
    road: MunicipalRoadCrossingReport,
    expected: Sequence[tuple[str, tuple[float, ...]]],
) -> dict[str, IndicioWithdrawal]:
    """Decisión de cada trozo de cada indicio publicado. Precondición: `check_signal_files` y
    `check_road_crossing_file`."""
    built_by = {(s.record_id, s.piece_index): s for s in built.stretches}
    planning_by = {(s.record_id, s.piece_index): s for s in planning.stretches}
    road_by = {(s.record_id, s.piece_index): s for s in road.stretches}
    return {
        record_id: IndicioWithdrawal(
            record_id,
            tuple(
                piece_withdrawal(
                    built_by[(record_id, k)], planning_by[(record_id, k)], road_by[(record_id, k)]
                )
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
    insignificant: int = 0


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
    intervals: Sequence[tuple[float, float]],
    length_m: float,
    loop: bool,
    min_run_m: float = INFRASTRUCTURE_MIN_RUN_M,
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
    return tuple(tuple(run) for run in runs if math.fsum(b - a for a, b in run) >= min_run_m - 1e-9)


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


def _runs_minus(
    runs: Sequence[tuple[tuple[float, float], ...]], taken: Sequence[tuple[float, float]]
) -> list[tuple[tuple[float, float], ...]]:
    """Cada racha menos los intervalos `taken`, a 0,01; las que quedan vacías se descartan."""
    found: list[tuple[tuple[float, float], ...]] = []
    for run in runs:
        rest = tuple(
            (_round(a), _round(b))
            for a, b in _subtract(run, sorted(taken))
            if _round(b) > _round(a)
        )
        if rest:
            found.append(rest)
    return found


def _planning_crossings(
    withdrawal: IndicioWithdrawal, entry: IndicioStretches, zone: TrailShape
) -> tuple[list[InfrastructureCrossing], int]:
    """Cruces con suelo de infraestructuras del planeamiento (#706) y los que no se aplican."""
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
    return found, unmapped


def _road_candidates(
    withdrawal: IndicioWithdrawal,
    entry: IndicioStretches,
    zone: TrailShape,
    planning: Sequence[InfrastructureCrossing],
) -> tuple[list[InfrastructureCrossing], int]:
    """Rachas de la red del IGN (#844, §2.1) menos los intervalos de los cruces de planeamiento
    del mismo trozo (CA5), con sus km si hay eje. Las de eje sin km suman al contador."""
    loop = isinstance(zone, Geometry)
    found: list[InfrastructureCrossing] = []
    unmapped = 0
    pieces: tuple[Line, ...] | None = None
    for piece in withdrawal.pieces:
        if not piece.road_inside:
            continue
        runs = infrastructure_runs(
            piece.road_inside, piece.length_m, loop, min(ROAD_ISLAND_MIN_RUN_M, piece.length_m)
        )
        taken = [
            interval
            for crossing in planning
            if crossing.piece_index == piece.piece_index
            for interval in crossing.along
        ]
        for run in _runs_minus(runs, taken):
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
                    origin="red_ign",
                )
            )
    return found, unmapped


def _removed_by_416(entry: IndicioStretches, withdrawal: IndicioWithdrawal) -> list[KmInterval]:
    """R de #416 más los km de los cruces de planeamiento ya aplicados, fundida por eje."""
    gone = withdrawal.withdrawn()
    return _merge_axes(
        [
            *(i for p in entry.pieces if p.piece_index in gone for i in p.km_intervals),
            *(i for c in withdrawal.crossings for i in c.km),
        ]
    )


def _apply_road_crossings(
    withdrawal: IndicioWithdrawal,
    entry: IndicioStretches,
    candidates: Sequence[InfrastructureCrossing],
) -> tuple[list[InfrastructureCrossing], int]:
    """Con eje (#844, §2.3): un cruce de la red del IGN se aplica solo en los tramos que deja
    vacíos. Para cada tramo S del corte de hoy que tocan los km de los cruces, se mira qué
    quedaría de S al restar además esos km (`_stretch_parts`, la misma función que `_cut`):
    si no queda nada, los cruces que tocan S se aplican en S, con sus km recortados a S y sin
    R; si queda alguna parte, no se aplican ahí. Un cruce que no vacía ningún tramo que toca
    suma a los parciales. Devuelve los aplicados y los parciales."""
    removed = _removed_by_416(entry, withdrawal)
    base = _cut(entry, withdrawal).remaining
    applied_km: dict[int, list[KmInterval]] = {}
    touched: set[int] = set()
    for part in base:
        stretch = part.stretch
        axis_removed = _on_axis(removed, stretch.axis)
        touching = [
            index
            for index, crossing in enumerate(candidates)
            if _touches(stretch.km_start, stretch.km_end, _on_axis(crossing.km, stretch.axis))
        ]
        if not touching:
            continue
        touched.update(touching)
        road_km = [i for index in touching for i in candidates[index].km]
        merged = _merge_axes([*(KmInterval(stretch.axis, a, b) for a, b in axis_removed), *road_km])
        left, _, _ = _stretch_parts(
            stretch.km_start,
            stretch.km_end,
            [(stretch.km_start, stretch.km_end)],
            _on_axis(merged, stretch.axis),
        )
        if left:
            continue
        for index in touching:
            for interval in _on_axis(candidates[index].km, stretch.axis):
                clipped = [(max(interval[0], stretch.km_start), min(interval[1], stretch.km_end))]
                for first, last in _subtract([c for c in clipped if c[1] > c[0]], axis_removed):
                    a, b = _round(first), _round(last)
                    if a < b:
                        applied_km.setdefault(index, []).append(KmInterval(stretch.axis, a, b))
    applied: list[InfrastructureCrossing] = []
    for index, crossing in enumerate(candidates):
        km = tuple(sorted(set(applied_km.get(index, ()))))
        if km:
            applied.append(replace(crossing, km=tuple(_merge_axes(km))))
    partial = sum(1 for index in touched if not applied_km.get(index))
    return applied, partial


def resolve_crossings(
    withdrawal: IndicioWithdrawal, entry: IndicioStretches, zone: TrailShape
) -> IndicioWithdrawal:
    """Cruces de un indicio. #706: `infrastructure_runs` (loop si la zona es `Geometry`) en
    cada trozo con `infrastructure_inside` y, con eje, sus km (`crossing_km_intervals`). Un
    cruce con eje y sin km no se aplica: suma a `crossings_unmapped` (CA13). #844 (ADR 0150): a
    continuación, las rachas de la red del IGN de cada trozo con `road_inside`, menos los
    intervalos de planeamiento del mismo trozo. Sin eje, cada racha es un cruce que parte el
    trozo; con eje, solo se aplica si deja vacío un tramo (`_apply_road_crossings`). Sin
    cruces ni contadores, devuelve el MISMO objeto (CA5, CA6)."""
    found, unmapped = _planning_crossings(withdrawal, entry, zone)
    candidates, road_unmapped = _road_candidates(withdrawal, entry, zone, found)
    road_applied: list[InfrastructureCrossing] = []
    road_partial = 0
    if candidates:
        if not entry.stretches:
            road_applied = candidates
        else:
            road_applied, road_partial = _apply_road_crossings(
                replace(withdrawal, crossings=tuple(found)), entry, candidates
            )
    if not found and not unmapped and not road_applied and not road_partial and not road_unmapped:
        return withdrawal
    return replace(
        withdrawal,
        crossings=(*found, *road_applied),
        crossings_unmapped=unmapped,
        road_partial=road_partial,
        road_unmapped=road_unmapped,
    )


def _stretch_parts(
    start: float,
    end: float,
    kept: Sequence[tuple[float, float]],
    removed: Sequence[tuple[float, float]],
) -> tuple[list[tuple[float, float]], int, int]:
    """Partes de un tramo [start, end] de un eje que quedan: (kept ∩ tramo) − removed, a 0,01,
    sin las de longitud nula, sin las de menos de `WITHDRAWAL_SLIVER_M` que tocan `removed`
    (CA10, CA12 de #416) ni las de menos de `STRETCH_DISCARD_BELOW_M` (#1007, ADR 0149). Devuelve
    las partes, cuántos residuos y cuántas partes no significativas se descartaron (una parte
    que toca y mide menos de 10 m cuenta como residuo, no dos veces). Lo comparten
    `_cut` y la regla de los cruces con la red del IGN (#844) para que no diverjan."""
    clipped = [(max(s, start), min(e, end)) for s, e in kept if min(e, end) > max(s, start)]
    parts: list[tuple[float, float]] = []
    slivers = insignificant = 0
    for first, last in _subtract(clipped, removed):
        km_start, km_end = _round(first), _round(last)
        if not km_start < km_end:
            continue
        if _round(km_end - km_start) < WITHDRAWAL_SLIVER_M and _touches(km_start, km_end, removed):
            slivers += 1
            continue
        if _round(km_end - km_start) < STRETCH_DISCARD_BELOW_M:
            insignificant += 1
            continue
        parts.append((km_start, km_end))
    return parts, slivers, insignificant


def _cut(entry: IndicioStretches, withdrawal: IndicioWithdrawal | None) -> _Cut:
    intact = tuple(RemainingStretch(s, None) for s in entry.stretches)
    if withdrawal is None or not withdrawal.affects_publication or not entry.stretches:
        return _Cut(intact, 0, 0, 0, 0)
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
    cut = withdrawn = slivers = insignificant = 0
    for stretch in entry.stretches:
        a, b = stretch.km_start, stretch.km_end
        removed = _on_axis(removed_all, stretch.axis)  # #904: solo lo de su eje
        kept = _on_axis(kept_all, stretch.axis)
        if not _touches(a, b, removed):
            remaining.append(RemainingStretch(stretch, None))
            continue
        spans, dropped, small = _stretch_parts(a, b, kept, removed)
        slivers += dropped
        insignificant += small
        parts: list[RemainingStretch] = []
        for km_start, km_end in spans:
            length = _round(km_end - km_start)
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
    return _Cut(tuple(remaining), cut, withdrawn, slivers, insignificant)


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
    road_method: str = ""
    road_provenance: Provenance | None = None
    road_sha256: str | None = None
    road_attribution: str | None = None


def withdrawal_sources(
    built: MunicipalBuiltZoneReport,
    planning: MunicipalPlanningStretchReport,
    road: MunicipalRoadCrossingReport | None = None,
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
        road_method=road.method if road is not None else "",
        road_provenance=road.layer_provenance if road is not None else None,
        road_sha256=road.layer_sha256 if road is not None else None,
        road_attribution=road.layer_attribution if road is not None else None,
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
    """Vías con un cruce que recorta algo (#751); interno, ordenadas, sin repetir. Solo los
    cruces de planeamiento: el texto público habla del suelo de infraestructuras (ADR 0132)."""
    road_crossings: int = 0  # cruces de la red del IGN aplicados que recortan algo (#844)
    road_metres: int = 0  # metros recortados por la red del IGN, fuera de #416 y planeamiento
    road_partial: int = 0  # cruces de la red del IGN con eje que no se aplican
    road_unmapped: int = 0  # cruces de la red del IGN con eje y sin km
    parts_insignificant: int = 0  # partes de menos de 10 m descartadas (#1007, ADR 0149)


def withdrawal_thresholds() -> dict[str, float]:
    """Umbrales del bloque `retirada` (ADR 0084 §6 y ADR 0128)."""
    return {
        "zona_edificada_distancia_m": BUILT_ZONE_DISTANCE_M,
        "zona_edificada_longitud_minima_m": BUILT_ZONE_MIN_RUN_M,
        "residuo_m": WITHDRAWAL_SLIVER_M,
        "longitud_descarte_m": STRETCH_DISCARD_BELOW_M,
        "hueco_fusion_m": STRETCH_MERGE_GAP_M,
        "infraestructura_longitud_minima_m": INFRASTRUCTURE_MIN_RUN_M,
        "red_ign_racha_minima_m": ROAD_ISLAND_MIN_RUN_M,
    }


def withdrawal_notes(
    withdrawals: Mapping[str, IndicioWithdrawal],
    entries: Mapping[str, IndicioStretches],
    sources: WithdrawalSources,
) -> WithdrawalNotes:
    """Recuentos de un municipio, en el orden de `withdrawals`."""
    indicios_withdrawn = indicios_cut = stretches_cut = stretches_withdrawn = slivers = 0
    insignificant = 0
    pieces: Counter[WithdrawalReason] = Counter()
    metres: dict[WithdrawalReason, list[float]] = {r: [] for r in WITHDRAWAL_REASONS}
    missing_built = missing_planning = 0
    crossings = unmapped = 0
    crossing_metres: list[float] = []
    road_count = road_partial = road_unmapped = 0
    road_metres: list[float] = []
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
        road_partial += withdrawal.road_partial
        road_unmapped += withdrawal.road_unmapped
        if not withdrawal.affects_publication:
            continue
        count, length = _crossing_counts(withdrawal, entry, "planeamiento")
        if count > 0 and entry.route_id is not None:
            infra_routes.add(entry.route_id)
        crossings += count
        crossing_metres.append(length)
        road_found, road_length = _crossing_counts(withdrawal, entry, "red_ign")
        road_count += road_found
        road_metres.append(road_length)
        cut = _cut(entry, withdrawal)
        stretches_cut += cut.stretches_cut
        stretches_withdrawn += cut.stretches_withdrawn
        slivers += cut.slivers
        insignificant += cut.insignificant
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
        parts_insignificant=insignificant,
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
        road_crossings=road_count,
        road_metres=math.floor(math.fsum(road_metres) + 0.5),
        road_partial=road_partial,
        road_unmapped=road_unmapped,
    )


def _crossing_counts(
    withdrawal: IndicioWithdrawal, entry: IndicioStretches, origin: CrossingOrigin
) -> tuple[int, float]:
    """Cruces de un origen que recortan algo que no retira ya otra regla y sus metros (CA4 de
    #706). Con eje: los km de cada cruce menos R de #416 y, para la red del IGN (#844), también
    los km de planeamiento; los metros, de la unión exacta (sin fundir). Sin eje: todos los
    cruces (están en trozos que se publican) y la suma de sus longitudes."""
    crossings = [c for c in withdrawal.crossings if c.origin == origin]
    if not crossings:
        return 0, 0.0
    if not entry.stretches:
        return len(crossings), math.fsum(c.length_m for c in crossings)
    gone = withdrawal.withdrawn()
    removed = _merge_axes(i for p in entry.pieces if p.piece_index in gone for i in p.km_intervals)
    if origin == "red_ign":
        removed = _merge_axes(
            [
                *removed,
                *(i for c in withdrawal.crossings if c.origin == "planeamiento" for i in c.km),
            ]
        )

    def rest_of(intervals: Sequence[KmInterval]) -> list[tuple[float, float]]:
        """Lo que queda de `intervals` tras R, eje por eje (#904)."""
        return [
            part
            for axis in sorted({i.axis for i in intervals})
            for part in _subtract(_on_axis(intervals, axis), _on_axis(removed, axis))
        ]

    count = sum(1 for c in crossings if rest_of(c.km))
    union: list[KmInterval] = []
    for interval in sorted(i for c in crossings for i in c.km):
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
        "red_ign": ROAD_CROSSING_METHOD,
    }
)
"""Métodos vigentes de las señales y de los tramos que usa la retirada."""

"""Retirada de trozos de indicio en zona edificada, urbana o urbanizable (historia #416,
ADR 0128).

La decisión es **por trozo** (`indicio_pieces`, ADR 0084 §2) con las dos señales ya
calculadas: la marca de zona edificada (#414, ADR 0084) y la categoría predominante del
planeamiento por trozo (#415, ADR 0096). Lo publicado es por tramo sobre el eje de la IDEM
(ADR 0097) o, sin eje, la zona entera; el puente son los intervalos de km de cada trozo (#729).
A cada tramo se le restan los km de los trozos retirados: no se recalcula el eje, no se pide
nada a Catastro y ningún fichero interno cambia.

Puro y determinista: solo stdlib y `domain`. Sin red ni LLM. Ningún motivo lleva un id.
"""

import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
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
from parcel_intel.domain.geometry import MultiLineGeometry, TrailShape
from parcel_intel.domain.indicio_pieces import indicio_pieces
from parcel_intel.domain.indicio_stretches import (
    STRETCH_MERGE_GAP_M,
    STRETCH_METHOD,
    STRETCH_MIN_LENGTH_M,
    IndicioStretch,
    IndicioStretches,
    line_between,
    stretch_id,
)
from parcel_intel.domain.planning_stretch import (
    PLANNING_STRETCH_METHOD,
    MunicipalPlanningStretchReport,
    PlanningContextCategory,
    StretchPlanning,
)
from parcel_intel.domain.provenance import Provenance

WITHDRAWAL_METHOD: Final = "retirada_trozos@1"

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
WITHDRAWAL_THRESHOLDS_NOTE: Final = "valores iniciales no validados"
WITHDRAWAL_POLICY: Final = (
    "Un trozo de indicio no se publica si está en zona edificada (construcciones a menos de"
    " la distancia indicada a lo largo de la longitud mínima indicada) o si la categoría de"
    " planeamiento que ocupa la mayor parte de su longitud es parcelación catalogada, suelo"
    " urbano o suelo urbanizable sectorizado o sin precisar. Si a un trozo le falta una de las"
    " dos señales, esa señal no lo retira. El indicio completo se conserva para la revisión"
    " interna."
)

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


@dataclass(frozen=True)
class IndicioWithdrawal:
    record_id: str
    pieces: tuple[PieceWithdrawal, ...]  # uno por trozo, por k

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


def _cut(entry: IndicioStretches, withdrawal: IndicioWithdrawal | None) -> _Cut:
    intact = tuple(RemainingStretch(s, None) for s in entry.stretches)
    if withdrawal is None or not withdrawal.any_withdrawn or not entry.stretches:
        return _Cut(intact, 0, 0, 0)
    if entry.route_id is None:
        raise ValueError("un indicio con tramos lleva su vía")
    gone = withdrawal.withdrawn()
    removed = _merge(i for p in entry.pieces if p.piece_index in gone for i in p.km_intervals)
    kept = _merge(i for p in entry.pieces if p.piece_index not in gone for i in p.km_intervals)
    remaining: list[RemainingStretch] = []
    cut = withdrawn = slivers = 0
    for stretch in entry.stretches:
        a, b = stretch.km_start, stretch.km_end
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
                        stretch_id=stretch_id(entry.record_id, entry.route_id, km_start, km_end),
                        km_start=km_start,
                        km_end=km_end,
                        length_m=length,
                        too_short=length < STRETCH_MIN_LENGTH_M,
                        municipality_code=stretch.municipality_code,
                        route_municipalities=stretch.route_municipalities,
                        line=line_between(stretch.line, km_start - a, km_end - a),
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
    `WITHDRAWAL_SLIVER_M` que tocan R (CA12) ni las de longitud nula a 0,01 m (CA10)."""
    return _cut(entry, withdrawal).remaining


def remaining_shape(zone: TrailShape, withdrawal: IndicioWithdrawal | None) -> TrailShape | None:
    """Geometría publicada de un indicio sin eje (CA11): `zone` tal cual si no se retira nada;
    la MultiLineString de los trozos que quedan si se retira alguno; None si todos."""
    if withdrawal is None or not withdrawal.any_withdrawn:
        return zone
    gone = withdrawal.withdrawn()
    kept = tuple(piece for k, piece in enumerate(indicio_pieces(zone)) if k not in gone)
    if not kept:
        return None
    return MultiLineGeometry(kept, zone.srid)


def indicio_kept(entry: IndicioStretches, withdrawal: IndicioWithdrawal | None) -> bool:
    """¿Sale alguna feature del indicio? Con eje, si queda algún tramo; sin eje, si queda
    algún trozo (CA3)."""
    if withdrawal is None or not withdrawal.any_withdrawn:
        return True
    if entry.stretches:
        return bool(remaining_stretches(entry, withdrawal))
    return not withdrawal.all_withdrawn


def measured_selection(
    zone: TrailShape, withdrawal: IndicioWithdrawal | None
) -> MultiLineGeometry | None:
    """Lo que mide la tabla de convergencia de un indicio recortado (CA2): los trozos que
    quedan. None si no se retira nada (la tabla sale como antes, CA13)."""
    if withdrawal is None or not withdrawal.any_withdrawn:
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


def withdrawal_thresholds() -> dict[str, float]:
    """Umbrales del bloque `retirada` (ADR 0084 §6 y ADR 0128)."""
    return {
        "zona_edificada_distancia_m": BUILT_ZONE_DISTANCE_M,
        "zona_edificada_longitud_minima_m": BUILT_ZONE_MIN_RUN_M,
        "residuo_m": WITHDRAWAL_SLIVER_M,
        "hueco_fusion_m": STRETCH_MERGE_GAP_M,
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
    routes: dict[str, set[WithdrawalReason]] = {}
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
        if not withdrawal.any_withdrawn:
            continue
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
    )


SIGNAL_METHODS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "zona_edificada": BUILT_ZONE_METHOD,
        "planeamiento": PLANNING_STRETCH_METHOD,
        "tramos": STRETCH_METHOD,
    }
)
"""Métodos vigentes de las señales y de los tramos que usa la retirada."""

"""Cruces con suelo de infraestructuras guardados en un fichero interno (historia #745, ADR 0131).

`publicar-discrepancias` es el único sitio donde existen los cruces con sus km
(`resolve_crossings`, ADR 0130 §3). Este módulo los convierte en registros sin ningún id interno
(solo el id público del indicio, ADR 0044) y calcula la huella de lo publicado con la que casan:
`huella_publicacion`, sha256 de la lista canónica `[tramo_id, huella_indicio@1]` de la colección
que se escribe. Solo stdlib.

Desde #904 (ADR 0160) un cruce de una vía con ejes secundarios va con el eje que más km suyos
lleva: `route_id` es su clave de eje (`axis_key`) y `km`, los km de ese eje. En el principal
nada cambia.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from parcel_intel.domain.geometry import Line, Point, TrailShape
from parcel_intel.domain.indicio_package import ReviewableIndicio, indicio_fingerprint
from parcel_intel.domain.indicio_pieces import indicio_pieces
from parcel_intel.domain.indicio_stretches import (
    IndicioStretches,
    KmInterval,
    dominant_axis,
    point_along,
)
from parcel_intel.domain.piece_withdrawal import (
    WITHDRAWAL_METHOD,
    IndicioWithdrawal,
    InfrastructureCrossing,
)
from parcel_intel.domain.strip_axis import axis_key

INFRASTRUCTURE_CROSSINGS_FORMAT: Final = "cruces_infraestructura@1"
_DECIMALS = 2


@dataclass(frozen=True)
class InfrastructureCrossingRecord:
    """Un cruce que se recorta. `indicio_id` es el id público (nunca un `record_id`)."""

    indicio_id: str
    route_id: str | None  # `vp-<CD_VP>` (`~<n>` en un eje secundario); None sin eje
    km: tuple[tuple[float, float], ...]  # metros sobre ese eje, 2 decimales; () sin eje
    length_m: float
    point: Point  # EPSG:25830, 2 decimales


@dataclass(frozen=True)
class MunicipalInfrastructureCrossings:
    municipality_code: str
    withdrawal_method: str
    publication_fingerprint: str  # 64 hex
    unmapped: int  # cruces con eje y sin km (CA13 de #706): solo cuentan
    crossings: tuple[InfrastructureCrossingRecord, ...]


@dataclass(frozen=True)
class StoredInfrastructureCrossing:
    """Lo que devuelve el lector: el punto ya en EPSG:4326 (lon, lat), 6 decimales."""

    indicio_id: str
    route_id: str | None
    km: tuple[tuple[float, float], ...]
    length_m: float
    lonlat: tuple[float, float]


@dataclass(frozen=True)
class StoredInfrastructureCrossings:
    municipality_code: str
    withdrawal_method: str
    publication_fingerprint: str
    unmapped: int
    crossings: tuple[StoredInfrastructureCrossing, ...]


def _round(value: float) -> float:
    return round(value, _DECIMALS) + 0.0


def _longest(intervals: Sequence[tuple[float, float]]) -> tuple[float, float]:
    """El intervalo más largo; con empate, el de menor inicio."""
    return max(intervals, key=lambda i: (i[1] - i[0], -i[0]))


def _axis_point(entry: IndicioStretches, km: Sequence[tuple[float, float]], axis: int) -> Point:
    """Punto medio del intervalo de km más largo, sobre la línea del tramo original del mismo
    eje que lo contiene; si ninguno, sobre el de km más cercano de ese eje (recortado a sus
    extremos)."""
    start, end = _longest(km)
    middle = (start + end) / 2
    same_axis = [s for s in entry.stretches if s.axis == axis] or list(entry.stretches)
    for stretch in same_axis:
        if stretch.km_start <= middle <= stretch.km_end:
            return point_along(stretch.line, middle - stretch.km_start)
    nearest = min(
        same_axis,
        key=lambda s: (max(s.km_start - middle, middle - s.km_end, 0.0), s.km_start),
    )
    return point_along(nearest.line, middle - nearest.km_start)


def _piece_point(piece: Line, along: Sequence[tuple[float, float]]) -> Point:
    """Punto medio del intervalo más largo, sobre el trozo del indicio (sin eje)."""
    start, end = _longest(along)
    return point_along(piece, (start + end) / 2)


def _on_dominant_axis(km: Sequence[KmInterval]) -> tuple[int, tuple[tuple[float, float], ...]]:
    axis = dominant_axis(km)
    return axis, tuple((i.start, i.end) for i in km if i.axis == axis)


def _crossing_point(
    crossing: InfrastructureCrossing,
    entry: IndicioStretches,
    pieces: Sequence[Line],
) -> Point:
    if crossing.km and entry.stretches:
        axis, km = _on_dominant_axis(crossing.km)
        x, y = _axis_point(entry, km, axis)
    else:
        x, y = _piece_point(pieces[crossing.piece_index], crossing.along)
    return (_round(x), _round(y))


def crossing_records(
    ids: Sequence[tuple[str, str]],
    stretches: Mapping[str, IndicioStretches],
    withdrawals: Mapping[str, IndicioWithdrawal],
    zones: Mapping[str, TrailShape],
) -> tuple[InfrastructureCrossingRecord, ...]:
    """Un registro por cruce APLICADO (`IndicioWithdrawal.crossings`) de cada indicio de `ids`
    (`(record_id, public_id)` en el orden del informe), también si el indicio se retira entero.
    Orden: el de `ids`, luego el trozo y luego el inicio del cruce. Un cruce que pasa por el
    arranque de un anillo (dos intervalos `along`) es un solo registro."""
    found: list[InfrastructureCrossingRecord] = []
    for record_id, public_id in ids:
        withdrawal = withdrawals.get(record_id)
        if withdrawal is None or not withdrawal.crossings:
            continue
        entry = stretches[record_id]
        pieces = indicio_pieces(zones[record_id])
        ordered = sorted(
            withdrawal.crossings,
            key=lambda c: (c.piece_index, min((a for a, _ in c.along), default=0.0)),
        )
        for crossing in ordered:
            axis, km = _on_dominant_axis(crossing.km)
            route = entry.route_id
            found.append(
                InfrastructureCrossingRecord(
                    indicio_id=public_id,
                    route_id=axis_key(route, axis) if crossing.km and route is not None else None,
                    km=tuple((_round(a), _round(b)) for a, b in km),
                    length_m=_round(crossing.length_m),
                    point=_crossing_point(crossing, entry, pieces),
                )
            )
    return tuple(found)


def publication_fingerprint(items: Sequence[ReviewableIndicio]) -> str:
    """sha256 (64 hex) del JSON canónico de `[[tramo_id, huella_indicio@1], …]` ordenado por
    `tramo_id`. Reutiliza la huella de cada tramo, que ignora textos y marcas de revisión: solo
    cambia si cambia algo sustantivo de lo publicado."""
    pairs = sorted([item.tramo_id, indicio_fingerprint(item)] for item in items)
    text = json.dumps(pairs, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def municipal_crossings(
    municipality_code: str,
    ids: Sequence[tuple[str, str]],
    stretches: Mapping[str, IndicioStretches],
    withdrawals: Mapping[str, IndicioWithdrawal],
    zones: Mapping[str, TrailShape],
    items: Sequence[ReviewableIndicio],
) -> MunicipalInfrastructureCrossings:
    """Los cruces de un municipio con la huella de la colección publicada `items`."""
    unmapped = sum(
        withdrawals[record_id].crossings_unmapped
        for record_id, _ in ids
        if record_id in withdrawals
    )
    records = crossing_records(ids, stretches, withdrawals, zones)
    return MunicipalInfrastructureCrossings(
        municipality_code=municipality_code,
        withdrawal_method=WITHDRAWAL_METHOD,
        publication_fingerprint=publication_fingerprint(items),
        unmapped=unmapped,
        crossings=records,
    )

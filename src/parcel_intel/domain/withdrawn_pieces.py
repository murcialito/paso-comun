"""Trozos retirados por #416 guardados en un fichero interno (historia #772, ADR 0136).

`publicar-discrepancias` es el único sitio donde existe la decisión por trozo (`PieceWithdrawal`,
ADR 0128). Este módulo convierte los trozos con motivo de #416 en registros sin ningún id
interno (ni `record_id`, ni `ti-`) y reutiliza la huella de lo publicado del ADR 0131
(`publication_fingerprint`) para casarlos con la colección que se escribe. Los cruces con
infraestructura (#706) no son trozos retirados y no entran. Solo stdlib.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from parcel_intel.domain.geometry import Line, TrailShape
from parcel_intel.domain.indicio_package import ReviewableIndicio
from parcel_intel.domain.indicio_pieces import indicio_pieces
from parcel_intel.domain.indicio_stretches import IndicioStretches
from parcel_intel.domain.infrastructure_crossing import publication_fingerprint
from parcel_intel.domain.piece_withdrawal import (
    WITHDRAWAL_METHOD,
    IndicioWithdrawal,
    WithdrawalReason,
)

WITHDRAWN_PIECES_FORMAT: Final = "trozos_retirados@1"
_DECIMALS = 2


@dataclass(frozen=True)
class WithdrawnPieceRecord:
    """Un trozo retirado. La línea va en EPSG:25830 a 0,01 m."""

    via: str | None  # `vp-<CD_VP>`; None sin eje
    reason: WithdrawalReason
    length_m: float
    km: tuple[tuple[float, float], ...]  # metros sobre el eje; () sin eje
    line: Line


@dataclass(frozen=True)
class MunicipalWithdrawnPieces:
    municipality_code: str
    method: str  # `WITHDRAWAL_METHOD`
    publication_fingerprint: str  # 64 hex
    pieces: tuple[WithdrawnPieceRecord, ...]


@dataclass(frozen=True)
class StoredWithdrawnPieces:
    """Lo que devuelve el lector; el CRS sigue siendo EPSG:25830."""

    municipality_code: str
    method: str
    publication_fingerprint: str
    pieces: tuple[WithdrawnPieceRecord, ...]


def _round(value: float) -> float:
    return round(value, _DECIMALS) + 0.0


def withdrawn_piece_records(
    stretches: Mapping[str, IndicioStretches],
    withdrawals: Mapping[str, IndicioWithdrawal],
    zones: Mapping[str, TrailShape],
) -> tuple[WithdrawnPieceRecord, ...]:
    """Un registro por trozo con motivo de #416 de cada indicio de `withdrawals`, sin repetidos,
    ordenados por (`via`, `km`, `linea`)."""
    found: set[WithdrawnPieceRecord] = set()
    for record_id, withdrawal in withdrawals.items():
        gone = [piece for piece in withdrawal.pieces if piece.reason is not None]
        if not gone:
            continue
        entry = stretches[record_id]
        lines = indicio_pieces(zones[record_id])
        km_by_piece = {p.piece_index: p.km_intervals for p in entry.pieces}
        for piece in gone:
            reason = piece.reason
            if reason is None:  # pragma: no cover - filtrado arriba
                continue
            km = tuple((_round(a), _round(b)) for a, b in km_by_piece.get(piece.piece_index, ()))
            found.add(
                WithdrawnPieceRecord(
                    via=entry.route_id if km else None,
                    reason=reason,
                    length_m=_round(piece.length_m),
                    km=km,
                    line=tuple((_round(x), _round(y)) for x, y in lines[piece.piece_index]),
                )
            )
    return tuple(
        sorted(
            found,
            key=lambda r: (r.via is not None, r.via or "", r.km, r.line, r.reason, r.length_m),
        )
    )


def municipal_withdrawn_pieces(
    municipality_code: str,
    stretches: Mapping[str, IndicioStretches],
    withdrawals: Mapping[str, IndicioWithdrawal],
    zones: Mapping[str, TrailShape],
    items: Sequence[ReviewableIndicio],
) -> MunicipalWithdrawnPieces:
    """Los trozos retirados de un municipio con la huella de la colección publicada `items`
    (ADR 0131). Un municipio sin trozos retirados lleva la lista vacía."""
    return MunicipalWithdrawnPieces(
        municipality_code=municipality_code,
        method=WITHDRAWAL_METHOD,
        publication_fingerprint=publication_fingerprint(items),
        pieces=withdrawn_piece_records(stretches, withdrawals, zones),
    )

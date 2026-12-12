"""Revisión de los trozos retirados por #416 que tienen señal de franja (historia #783, ADR 0138).

La regla de #416 (ADR 0128) retira de lo publicado los trozos de indicio en zona edificada,
parcelación catalogada o suelo urbano o urbanizable; #772 (ADR 0136) los guarda en el fichero
interno `trozos_retirados@1`. Aquí se cruzan con las señales de franja (`parcela_en_franja` y
`estrechamiento_via_pecuaria`, confianza media o alta; SIGPAC no cuenta) para que la revisora
los vea en lugar de que se pierdan en silencio.

- El elemento revisable es (municipio, pieza, trozo), con id `retirado/<pieza>/<k>`, `k` el
  ordinal (1…9999) del trozo entre los asociados a esa pieza, en el orden del fichero. El ordinal
  no localiza nada: el registro de `curated/` solo lleva pieza y ordinal.
- Un trozo se asocia a la pieza de su vía (`vp-<CD_VP>`) cuyo polígono contiene su **punto
  medio**; sin rescate por distancia (un trozo mal asociado es peor que uno contado).
- La huella cubre pieza, ordinal, vía, motivo, km, longitud, línea a 0,01 m y la huella de cada
  señal que lo califica; nunca fechas de descarga. Si cambia, la decisión caduca.
- La decisión es un registro interno: no publica nada. Solo stdlib.
"""

import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from parcel_intel.domain.candidate_review import (
    TRANSITION,
    ReviewerRoster,
    is_sha256,
    note_problem,
)
from parcel_intel.domain.geometry import Geometry, Point, TrailShape, point_in_any_ring
from parcel_intel.domain.human_review import github_user_key, is_github_user
from parcel_intel.domain.piece_withdrawal import WithdrawalReason
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.review_resolution import (
    EffectiveStatus,
    ReviewMode,
    ReviewResolutionError,
    resolve_reviews,
)
from parcel_intel.domain.strip_package import (
    FRACTION_DECIMALS,
    STRIP_QUEUE_CONFIDENCES,
    WITHDRAWN_STRIP_ID_RE,
    WITHDRAWN_STRIP_PACKAGE_SCHEMA,
    WITHDRAWN_STRIP_PREFIX,
    WITHDRAWN_STRIP_SIGNALS,
    WithdrawnStripPackage,
    WithdrawnStripSignal,
    affected_fraction,
    strip_evidence,
)
from parcel_intel.domain.strip_parcel_sources import StripSignalName
from parcel_intel.domain.strip_review import (
    PIECE_ID_RE,
    StripIndicio,
    StripReviewStatus,
    strip_fingerprint,
)
from parcel_intel.domain.strip_signals import STRIP_SIGNALS, StripSignalSpec
from parcel_intel.domain.withdrawn_pieces import StoredWithdrawnPieces, WithdrawnPieceRecord

__all__ = [
    "WITHDRAWN_STRIP_ID_RE",
    "WITHDRAWN_STRIP_PACKAGE_SCHEMA",
    "WITHDRAWN_STRIP_PREFIX",
    "WITHDRAWN_STRIP_REASON_TEXTS",
    "WITHDRAWN_STRIP_REVIEWS_DIRECTORY",
    "WITHDRAWN_STRIP_SIGNALS",
]

WITHDRAWN_STRIP_REVIEWS_DIRECTORY: Final = "retirados"
MAX_ORDINAL: Final = 9999
LINEAR_PIECE_TOLERANCE_M: Final = 1.0
_COORDINATE_DECIMALS: Final = 2
_QUEUE_STATUSES: Final[frozenset[EffectiveStatus]] = frozenset({"proposed", "stale", "en_disputa"})
_CONFIDENCE_ORDER: Final = {band: position for position, band in enumerate(STRIP_QUEUE_CONFIDENCES)}

_TAIL: Final = "; señal de franja media o alta"
WITHDRAWN_STRIP_REASON_TEXTS: Final[Mapping[WithdrawalReason, str]] = {
    "parcelacion_catalogada": "Retirado del mapa por parcelación catalogada" + _TAIL,
    "zona_edificada": "Retirado del mapa por zona edificada" + _TAIL,
    "suelo_urbano": "Retirado del mapa por suelo urbano" + _TAIL,
    "suelo_urbanizable": "Retirado del mapa por suelo urbanizable" + _TAIL,
}
"""Motivo fijo de cada `WithdrawalReason`, tal como lo ve la revisora (ADR 0138 §5)."""


class InvalidWithdrawnStripReviewError(ValueError):
    """Una revisión de trozo retirado no cumple sus invariantes. El mensaje empieza por
    `retirado/<pieza>/<k>` (o «revisión» si no son válidos) y nunca repite el valor."""


@dataclass(frozen=True)
class TrailPieceRef:
    """Lo mínimo de una pieza `via` de la capa para asociar un trozo. EPSG:25830."""

    piece_id: str
    trail_code: str  # CD_VP
    name: str
    trail_type: str
    geometry: TrailShape


@dataclass(frozen=True)
class WithdrawnStrip:
    """Un trozo asociado a una pieza con señal que califica."""

    municipality_code: str
    piece: TrailPieceRef
    ordinal: int
    record: WithdrawnPieceRecord
    signals: tuple[StripIndicio, ...]  # las que califican, ordenadas (banda, -fracción, señal)

    @property
    def key(self) -> str:
        return withdrawn_strip_key(self.piece.piece_id, self.ordinal)


def withdrawn_strip_key(piece_id: str, ordinal: int) -> str:
    return f"{WITHDRAWN_STRIP_PREFIX}/{piece_id}/{ordinal}"


@dataclass(frozen=True)
class WithdrawnStripAssociation:
    strips: tuple[WithdrawnStrip, ...]
    without_route: int  # trozos sin eje (`via` nula)
    without_piece: int  # con vía, pero ninguna pieza de la vía contiene su punto medio
    without_signal: int  # con pieza, pero sin señal de franja media o alta que cuente


def midpoint(line: Sequence[Point]) -> Point:
    """El punto a media longitud de la línea (a lo largo de sus segmentos)."""
    total = sum(math.dist(a, b) for a, b in zip(line, line[1:], strict=False))
    half = total / 2
    walked = 0.0
    for a, b in zip(line, line[1:], strict=False):
        step = math.dist(a, b)
        if step > 0 and walked + step >= half:
            ratio = (half - walked) / step
            return (a[0] + (b[0] - a[0]) * ratio, a[1] + (b[1] - a[1]) * ratio)
        walked += step
    return line[0]


def _distance_to_segment(point: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length_squared = dx * dx + dy * dy
    if length_squared == 0:
        return math.dist(point, a)
    t = max(0.0, min(1.0, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / length_squared))
    return math.dist(point, (a[0] + t * dx, a[1] + t * dy))


def _covers(shape: TrailShape, point: Point) -> bool:
    """El polígono contiene el punto; una pieza lineal, si queda a ≤ 1 m."""
    if isinstance(shape, Geometry):
        return point_in_any_ring(point, shape.rings)
    return any(
        _distance_to_segment(point, a, b) <= LINEAR_PIECE_TOLERANCE_M
        for line in shape.lines
        for a, b in zip(line, line[1:], strict=False)
    )


def _contained_vertices(shape: TrailShape, line: Sequence[Point]) -> int:
    return sum(1 for vertex in line if _covers(shape, vertex))


def _owner(pieces: Sequence[TrailPieceRef], line: Sequence[Point]) -> TrailPieceRef | None:
    """La pieza que contiene el punto medio; con varias, la que contiene más vértices del
    trozo y, a igualdad, la de menor `piece_id`."""
    middle = midpoint(line)
    found = [piece for piece in pieces if _covers(piece.geometry, middle)]
    if not found:
        return None
    return min(found, key=lambda p: (-_contained_vertices(p.geometry, line), p.piece_id))


def associate_withdrawn_strips(
    municipality_code: str,
    stored: StoredWithdrawnPieces,
    pieces: Sequence[TrailPieceRef],
    indicios: Sequence[StripIndicio],
    signals: frozenset[StripSignalName] = WITHDRAWN_STRIP_SIGNALS,
) -> WithdrawnStripAssociation:
    """Cruza los trozos del fichero con las piezas de su vía y con las señales de franja que
    califican (alta o media, en `signals`). Los que no entran se cuentan por su motivo."""
    by_code: dict[str, list[TrailPieceRef]] = {}
    for piece in pieces:
        by_code.setdefault(piece.trail_code, []).append(piece)
    qualifying: dict[str, list[StripIndicio]] = {}
    for indicio in indicios:
        if indicio.signal in signals and indicio.confidence in STRIP_QUEUE_CONFIDENCES:
            qualifying.setdefault(indicio.piece_id, []).append(indicio)
    ordinals: dict[str, int] = {}
    strips: list[WithdrawnStrip] = []
    without_route = without_piece = without_signal = 0
    for record in stored.pieces:
        if record.via is None:
            without_route += 1
            continue
        owner = _owner(by_code.get(record.via.removeprefix("vp-"), ()), record.line)
        if owner is None:
            without_piece += 1
            continue
        ordinals[owner.piece_id] = ordinal = ordinals.get(owner.piece_id, 0) + 1
        found = qualifying.get(owner.piece_id)
        if not found:
            without_signal += 1
            continue
        if ordinal > MAX_ORDINAL:
            raise ValueError("demasiados trozos retirados en una pieza")
        ordered = tuple(
            sorted(
                found,
                key=lambda i: (_CONFIDENCE_ORDER[i.confidence], -affected_fraction(i), i.signal),
            )
        )
        strips.append(WithdrawnStrip(municipality_code, owner, ordinal, record, ordered))
    return WithdrawnStripAssociation(tuple(strips), without_route, without_piece, without_signal)


def _rounded(value: float, decimals: int) -> float:
    return round(value, decimals) + 0.0


def withdrawn_strip_fingerprint(strip: WithdrawnStrip) -> str:
    """Huella del trozo (64 hex, ADR 0138 §4): municipio, pieza, ordinal, vía, motivo, km,
    longitud, línea a 0,01 m y (señal, huella) de cada señal que lo califica. Excluye las
    procedencias: volver a descargar con el mismo resultado no caduca nada."""
    record = strip.record
    payload = {
        "municipio": strip.municipality_code,
        "pieza": strip.piece.piece_id,
        "trozo": strip.ordinal,
        "via": record.via,
        "motivo": record.reason,
        "km": [
            [_rounded(a, _COORDINATE_DECIMALS), _rounded(b, _COORDINATE_DECIMALS)]
            for a, b in record.km
        ],
        "longitud_m": _rounded(record.length_m, _COORDINATE_DECIMALS),
        "linea": [
            [_rounded(x, _COORDINATE_DECIMALS), _rounded(y, _COORDINATE_DECIMALS)]
            for x, y in record.line
        ],
        "senales": sorted([i.signal, strip_fingerprint(i)] for i in strip.signals),
    }
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class WithdrawnStripReview:
    """Decisión de una revisora sobre un trozo retirado. Siempre lleva la huella: un trozo
    renumerado nunca hereda la decisión de otro."""

    piece_id: str
    ordinal: int
    status: StripReviewStatus
    reviewed_by: str
    reviewed_at: datetime
    strip_sha256: str
    review_note: str | None = None

    def __post_init__(self) -> None:
        if PIECE_ID_RE.fullmatch(self.piece_id) is None:
            raise InvalidWithdrawnStripReviewError("revisión: pieza no cumple el formato de id")
        if not 1 <= self.ordinal <= MAX_ORDINAL:
            raise InvalidWithdrawnStripReviewError("revisión: trozo fuera de 1…9999")
        if self.status not in ("approved", "rejected"):
            self._fail("estado de revisión desconocido")
        if not is_github_user(self.reviewed_by):
            self._fail("la revisión necesita reviewed_by (usuario de GitHub)")
        if not isinstance(self.reviewed_at, datetime) or self.reviewed_at.tzinfo is None:
            self._fail("la revisión necesita reviewed_at con zona horaria")
        if not is_sha256(self.strip_sha256):
            self._fail("huella_sha256 debe ser 64 hex minúsculas")
        if self.review_note is not None:
            problem = note_problem(self.review_note)
            if problem is not None:
                self._fail(problem)
        if self.status == "rejected" and self.review_note is None:
            self._fail("una revisión rechazado necesita review_note")

    @property
    def key(self) -> str:
        return withdrawn_strip_key(self.piece_id, self.ordinal)

    @property
    def approved_sha256(self) -> str | None:
        return self.strip_sha256

    def _fail(self, reason: str) -> None:
        raise InvalidWithdrawnStripReviewError(f"{self.key}: {reason}")


@dataclass(frozen=True)
class WithdrawnStripReviewSet:
    """Lo que devuelve el port: las decisiones de un municipio y la política vigente."""

    reviews: tuple[WithdrawnStripReview, ...] = ()
    roster: ReviewerRoster = TRANSITION


@dataclass(frozen=True)
class ReviewedWithdrawnStrip:
    strip: WithdrawnStrip
    fingerprint: str
    status: EffectiveStatus
    reviews: tuple[WithdrawnStripReview, ...]
    used: tuple[WithdrawnStripReview, ...]
    mode: ReviewMode | None


@dataclass(frozen=True)
class WithdrawnStripState:
    municipality_code: str
    strips: tuple[ReviewedWithdrawnStrip, ...]  # por clave
    orphans: tuple[WithdrawnStripReview, ...]  # decisiones sin trozo que las califique
    roster: ReviewerRoster = TRANSITION

    def resolved(self) -> int:
        """Trozos con una decisión vigente (aprobada o rechazada)."""
        return sum(1 for item in self.strips if item.status in ("approved", "rejected"))


def reconcile_withdrawn_strips(
    municipality_code: str, strips: Sequence[WithdrawnStrip], reviews: WithdrawnStripReviewSet
) -> WithdrawnStripState:
    """Cruza los trozos con sus decisiones y resuelve el estado de cada uno (tabla común).
    Un rechazo con otra huella también caduca (`stale`): la decisión nunca se arrastra a un
    trozo distinto. Errores sin valores, por `retirado/<pieza>/<k>`."""
    keys = [strip.key for strip in strips]
    if len(set(keys)) != len(keys):
        raise InvalidWithdrawnStripReviewError("revisión: trozo repetido en la entrada")
    by_key: dict[str, list[WithdrawnStripReview]] = {}
    for review in reviews.reviews:
        group = by_key.setdefault(review.key, [])
        reviewer = github_user_key(review.reviewed_by)
        if any(github_user_key(r.reviewed_by) == reviewer for r in group):
            raise InvalidWithdrawnStripReviewError(
                f"{review.key}: reviewed_by repetido para el mismo trozo"
            )
        group.append(review)
    reviewed: list[ReviewedWithdrawnStrip] = []
    for strip in sorted(strips, key=lambda s: (s.piece.piece_id, s.ordinal)):
        fingerprint = withdrawn_strip_fingerprint(strip)
        found = tuple(by_key.get(strip.key, ()))
        try:
            status, used, mode = resolve_reviews(found, fingerprint, reviews.roster)
        except ReviewResolutionError as error:
            raise InvalidWithdrawnStripReviewError(f"{strip.key}: {error}") from error
        if status == "rejected" and any(r.strip_sha256 != fingerprint for r in used):
            status, mode = "stale", None
        reviewed.append(ReviewedWithdrawnStrip(strip, fingerprint, status, found, used, mode))
    present = set(keys)
    orphans = tuple(
        sorted(
            (r for r in reviews.reviews if r.key not in present),
            key=lambda r: (r.piece_id, r.ordinal, github_user_key(r.reviewed_by)),
        )
    )
    return WithdrawnStripState(municipality_code, tuple(reviewed), orphans, reviews.roster)


@dataclass(frozen=True)
class QueuedWithdrawnStrip:
    strip: WithdrawnStrip
    fingerprint: str
    status: EffectiveStatus  # proposed | stale | en_disputa


def withdrawn_strip_queue(state: WithdrawnStripState) -> tuple[QueuedWithdrawnStrip, ...]:
    """Los trozos pendientes de revisar (no resueltos), por clave. El orden de la cola común
    lo fija `queue_order_key` sobre los paquetes."""
    return tuple(
        QueuedWithdrawnStrip(item.strip, item.fingerprint, item.status)
        for item in state.strips
        if item.status in _QUEUE_STATUSES
    )


def build_withdrawn_strip_package(
    item: QueuedWithdrawnStrip,
    signal_provenance: Mapping[StripSignalName, Sequence[Provenance]],
    layer_provenance: Provenance,
    withdrawal_method: str,
    withdrawal_fingerprint: str,
    specs: Mapping[StripSignalName, StripSignalSpec] = STRIP_SIGNALS,
) -> WithdrawnStripPackage:
    strip = item.strip
    record = strip.record
    return WithdrawnStripPackage(
        municipality_code=strip.municipality_code,
        franja_id=strip.key,
        piece_id=strip.piece.piece_id,
        ordinal=strip.ordinal,
        name=strip.piece.name,
        trail_type=strip.piece.trail_type,
        reason=record.reason,
        reason_text=WITHDRAWN_STRIP_REASON_TEXTS[record.reason],
        length_m=record.length_m,
        km=record.km,
        signals=tuple(
            WithdrawnStripSignal(
                signal=i.signal,
                method=i.method,
                confidence=i.confidence,
                fraction=round(i.fraction, FRACTION_DECIMALS) + 0.0,
                affected_fraction=affected_fraction(i),
                evidence=strip_evidence(i, specs),
                provenance=tuple(signal_provenance[i.signal]),
            )
            for i in strip.signals
        ),
        status=item.status,
        fingerprint=item.fingerprint,
        piece_geometry=strip.piece.geometry,
        line=record.line,
        layer_provenance=layer_provenance,
        withdrawal_method=withdrawal_method,
        withdrawal_fingerprint=withdrawal_fingerprint,
    )

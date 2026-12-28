"""Traslado de revisiones al elemento equivalente tras un cambio de criterio — historia #847,
ADR 0148 (`traslado_revision@1`).

Un cambio de criterio (`discrepancia_trazados@4`, ADR 0147) cambia los ids de los tramos y de
los candidatos. Las revisiones y las comprobaciones de campo **vigentes** de un elemento viejo
pasan al único elemento nuevo equivalente; los casos ambiguos o sin pareja quedan huérfanos con
un motivo cerrado y se listan para el fundador.

- Las revisiones originales no se tocan nunca: el traslado es una entrada aparte
  (`curated/<colección>/<ine>/traslados/`) y la resolución presenta la revisión original sobre el
  elemento nuevo, con todos sus campos, salvo los que dependen del elemento (id, indicio, huella).
- Una revisión trasladada vale mientras la huella del elemento sea la de destino.
- Los traslados se encadenan en el orden de entrada: un destino puede ser origen de uno posterior.

Los mensajes de error son fijos y no repiten valores. Solo stdlib y `domain`.
"""

import math
import re
from collections import Counter
from collections.abc import Callable, Collection, Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final, Literal, get_args

from parcel_intel.domain.geometry import Line, MultiLineGeometry, distance_point_to_shape
from parcel_intel.domain.human_review import github_user_key
from parcel_intel.domain.indicio_stretches import STRETCH_DISCARD_BELOW_M

TRANSFER_METHOD: Final = "traslado_revision@1"
TRANSFER_MIN_OVERLAP: Final = 0.5
"""Valor inicial NO validado: solape / max(longitud vieja, nueva). Se mide en CA8 de #847."""
TRANSFER_STRETCH_TOLERANCE_M: Final = 2.0
"""Candidatos: distancia a la que un metro de un tramo cuenta como solapado con el otro."""
TRANSFER_SAMPLE_STEP_M: Final = 1.0
"""Candidatos: densificado de las polilíneas para medir el solape mutuo."""
SHORT_STRETCH_KM: Final = 0.001
"""Indicios: por debajo de 1 m los dos, el solape solo vale si los intervalos son iguales."""

TransferCollection = Literal["indicios", "candidatos"]
NoTransferReason = Literal[
    "ambiguo_varios_destinos",
    "ambiguo_varios_origenes",
    "sin_pareja",
    "solape_insuficiente",
    "tipo_distinto",
    "via_distinta",
    "no_vigente",
    "tramo_no_significativo",
    "cubierto_por_red_ign",
    "retirado_por_cruce",
]
TRANSFER_COLLECTIONS: Final[tuple[str, ...]] = get_args(TransferCollection)
NO_TRANSFER_REASONS: Final[tuple[str, ...]] = get_args(NoTransferReason)

# Orden de comprobación de un par (CA2): el motivo de un descarte es el primero que falla.
_PAIR_CHECKS: Final[tuple[NoTransferReason, ...]] = (
    "sin_pareja",
    "solape_insuficiente",
    "tipo_distinto",
    "via_distinta",
)

# Mensajes fijos de validación (CA6): sin ids ni valores.
ORIGIN_WITHOUT_REVIEW: Final = "traslados: un traslado tiene un origen sin revisión"
TARGET_NOT_PUBLISHED: Final = "traslados: un traslado tiene un destino no publicado"
TARGET_INDICIO_MISMATCH: Final = "traslados: un traslado tiene un indicio de destino distinto"
TARGET_REPEATED: Final = "traslados: un destino está repetido"
BAD_FINGERPRINT: Final = "traslados: una huella está mal formada"
UNKNOWN_REASON: Final = "traslados: un motivo de sin_traslado es desconocido"
BAD_ID: Final = "traslados: un id no cumple el formato de su colección"
BAD_OVERLAP: Final = "traslados: un solape no está entre 0 y 1"
BAD_COLLECTION: Final = "traslados: colección desconocida"


# Las mismas formas que `indicio_package.TRAMO_ID_RE` y `candidate_review.CANDIDATE_ID_RE`, aquí
# para que `candidate_review` e `indicio_review` puedan importar este módulo sin ciclo.
TRAMO_ID_RE: Final = re.compile(r"^[0-9a-f]{16}(-[1-9][0-9]*)?$")
_CANDIDATE_ID_RE: Final = re.compile(r"[0-9a-f]{16}")
_SHA256_RE: Final = re.compile(r"[0-9a-f]{64}")


def is_candidate_id(value: object) -> bool:
    return isinstance(value, str) and _CANDIDATE_ID_RE.fullmatch(value) is not None


def is_sha256(value: object) -> bool:
    return isinstance(value, str) and _SHA256_RE.fullmatch(value) is not None


class InvalidReviewTransferError(ValueError):
    """Un traslado no cumple sus invariantes. Mensaje fijo, sin valores."""


def _is_element_id(collection: str, value: object) -> bool:
    if collection == "indicios":
        return isinstance(value, str) and TRAMO_ID_RE.fullmatch(value) is not None
    return is_candidate_id(value)


def _indicio_ok(collection: str, value: object) -> bool:
    if collection == "indicios":
        return isinstance(value, str) and TRAMO_ID_RE.fullmatch(value) is not None
    return value is None


@dataclass(frozen=True)
class TransferElement:
    """Vista mínima de un elemento revisable, viejo o nuevo."""

    element_id: str  # tramo_id o candidate_id
    indicio: str | None  # indicio_id (None en candidatos)
    previous_ids: tuple[str, ...]  # ids_anteriores del indicio (vacío en candidatos)
    kind: str  # tipo del indicio; en candidatos, fuente y trazado
    route: str | None  # axis_key(tramo.via, tramo.eje) (None sin vía y en candidatos; ADR 0160 §7)
    interval_km: tuple[float, float] | None  # km_inicio, km_fin si con_eje
    lines: tuple[Line, ...]  # tramo de candidato en EPSG:25830 (vacío en indicios)
    fingerprint: str  # huella vigente (indicio_fingerprint / candidate_fingerprint)
    length_m: float | None = None
    """`longitud_m` publicada del tramo (None sin eje y en candidatos; ADR 0149)."""


@dataclass(frozen=True)
class CrossingFootprint:
    """Vista mínima de un registro de `cruces_infraestructura@2` (#852, ADR 0150 §6)."""

    indicio: str  # id público nuevo
    previous_ids: tuple[str, ...]
    route: str | None
    km: tuple[tuple[float, float], ...]  # metros sobre el eje de `route`, como en el fichero
    indicio_published: bool  # ¿sale alguna feature del indicio nuevo?


@dataclass(frozen=True)
class ReviewTransfer:
    collection: TransferCollection
    origin_id: str
    origin_indicio: str | None
    origin_fingerprint: str
    target_id: str
    target_indicio: str | None
    target_fingerprint: str
    overlap: float  # redondeado a 3 decimales

    def __post_init__(self) -> None:
        if self.collection not in TRANSFER_COLLECTIONS:
            raise InvalidReviewTransferError(BAD_COLLECTION)
        for value in (self.origin_id, self.target_id):
            if not _is_element_id(self.collection, value):
                raise InvalidReviewTransferError(BAD_ID)
        for indicio in (self.origin_indicio, self.target_indicio):
            if not _indicio_ok(self.collection, indicio):
                raise InvalidReviewTransferError(BAD_ID)
        if not is_sha256(self.origin_fingerprint) or not is_sha256(self.target_fingerprint):
            raise InvalidReviewTransferError(BAD_FINGERPRINT)
        if (
            isinstance(self.overlap, bool)
            or not isinstance(self.overlap, int | float)
            or not 0.0 <= self.overlap <= 1.0
        ):
            raise InvalidReviewTransferError(BAD_OVERLAP)


@dataclass(frozen=True)
class NoTransfer:
    collection: TransferCollection
    origin_id: str
    reason: NoTransferReason
    related: tuple[str, ...] = ()  # destinos posibles (ambiguos), ordenados

    def __post_init__(self) -> None:
        if self.collection not in TRANSFER_COLLECTIONS:
            raise InvalidReviewTransferError(BAD_COLLECTION)
        if not _is_element_id(self.collection, self.origin_id):
            raise InvalidReviewTransferError(BAD_ID)
        if self.reason not in NO_TRANSFER_REASONS:
            raise InvalidReviewTransferError(UNKNOWN_REASON)
        if not all(_is_element_id(self.collection, value) for value in self.related):
            raise InvalidReviewTransferError(BAD_ID)


@dataclass(frozen=True)
class ReviewTransferFile:
    """Una pasada de traslado de un municipio y una colección (`traslados_revision@1`). Se
    escribe una vez y nunca se edita."""

    collection: TransferCollection
    municipality_code: str
    date: str  # AAAA-MM-DD
    origin_criterion: str
    target_criterion: str
    threshold: float
    commit: str | None  # commit de site/datos usado como lado anterior
    previous_candidates: str | None  # ruta del fichero de candidatos anterior
    transfers: tuple[ReviewTransfer, ...]
    no_transfers: tuple[NoTransfer, ...]

    def __post_init__(self) -> None:
        if self.collection not in TRANSFER_COLLECTIONS:
            raise InvalidReviewTransferError(BAD_COLLECTION)
        if any(t.collection != self.collection for t in self.transfers) or any(
            n.collection != self.collection for n in self.no_transfers
        ):
            raise InvalidReviewTransferError(BAD_COLLECTION)
        targets = [t.target_id for t in self.transfers]
        if len(set(targets)) != len(targets):
            raise InvalidReviewTransferError(TARGET_REPEATED)


# --- Solape ----------------------------------------------------------------------------------


def km_overlap(a: tuple[float, float] | None, b: tuple[float, float] | None) -> float:
    """`|[a,b] ∩ [c,d]| / max(b−a, d−c)`. Sin eje los dos, 1; uno solo sin eje, 0. Si los dos
    miden menos de 1 m, 1 solo si los intervalos son iguales."""
    if a is None and b is None:
        return 1.0
    if a is None or b is None:
        return 0.0
    length = max(a[1] - a[0], b[1] - b[0])
    if a[1] - a[0] < SHORT_STRETCH_KM and b[1] - b[0] < SHORT_STRETCH_KM:
        return 1.0 if a == b else 0.0
    shared = max(0.0, min(a[1], b[1]) - max(a[0], b[0]))
    return shared / length if length > 0 else 0.0


def base_route(route: str) -> str:
    """La vía de una clave de eje (`vp-…~n` → `vp-…`; el principal, tal cual; ADR 0160 §4)."""
    return route.split("~", 1)[0]


def _covered_fraction(lines: Sequence[Line], other: MultiLineGeometry, tolerance: float) -> float:
    total = 0.0
    covered = 0.0
    for line in lines:
        for (x0, y0), (x1, y1) in zip(line, line[1:], strict=False):
            length = math.hypot(x1 - x0, y1 - y0)
            if length == 0:
                continue
            pieces = max(1, math.ceil(length / TRANSFER_SAMPLE_STEP_M))
            step = length / pieces
            for k in range(pieces):
                t = (k + 0.5) / pieces
                point = (x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
                total += step
                if distance_point_to_shape(point, other) <= tolerance:
                    covered += step
    return covered / total if total > 0 else 0.0


def stretch_overlap(
    a: Sequence[Line], b: Sequence[Line], tolerance: float = TRANSFER_STRETCH_TOLERANCE_M
) -> float:
    """Solape mutuo de dos polilíneas: el mínimo de los dos cocientes «longitud a ≤ tolerancia de
    la otra / longitud propia», densificado a 1 m."""
    if not any(len(line) >= 2 for line in a) or not any(len(line) >= 2 for line in b):
        return 0.0
    shape_a = MultiLineGeometry(tuple(a), 25830)
    shape_b = MultiLineGeometry(tuple(b), 25830)
    return min(_covered_fraction(a, shape_b, tolerance), _covered_fraction(b, shape_a, tolerance))


# --- Correspondencia -------------------------------------------------------------------------


def _pair(
    collection: TransferCollection, old: TransferElement, new: TransferElement
) -> tuple[NoTransferReason | None, float]:
    """El primer motivo que falla (en el orden de CA2) o None, y el solape."""
    if collection == "indicios":
        known = old.indicio is not None and (
            old.indicio == new.indicio or old.indicio in new.previous_ids
        )
        if not known:
            return "sin_pareja", 0.0
        unit_to_stretches = old.interval_km is None and new.interval_km is not None
        if unit_to_stretches:
            # De unidad a tramos (ADR 0160 §7): el indicio viejo, sin eje, y un tramo nuevo de la
            # misma vía base (sea del eje que sea) se emparejan con solape 1. La regla 1→1 de
            # siempre decide después si se traslada (un solo tramo) o es ambiguo.
            same_route = old.route is not None and new.route is not None
            overlap = 1.0 if same_route and old.route == base_route(str(new.route)) else 0.0
        else:
            overlap = km_overlap(old.interval_km, new.interval_km)
        if overlap < TRANSFER_MIN_OVERLAP:
            return "solape_insuficiente", overlap
        if old.kind != new.kind:
            return "tipo_distinto", overlap
        if (old.route != new.route) and not unit_to_stretches:
            return "via_distinta", overlap
        return None, overlap
    if old.kind != new.kind:
        return "sin_pareja", 0.0
    overlap = stretch_overlap(old.lines, new.lines)
    if overlap < TRANSFER_MIN_OVERLAP:
        return "solape_insuficiente", overlap
    return None, overlap


def match_elements(
    collection: TransferCollection,
    old: Sequence[TransferElement],
    new: Sequence[TransferElement],
    reviewed: Collection[str],
    road_covered: Collection[str] = (),
    crossings: Sequence[CrossingFootprint] = (),
) -> tuple[tuple[ReviewTransfer, ...], tuple[NoTransfer, ...]]:
    """Regla de correspondencia del ADR 0148 §1, solo para los elementos viejos de `reviewed`.
    Se traslada si el viejo tiene exactamente un candidato nuevo y ese nuevo lo es de un solo
    viejo revisado. Sin candidato, el motivo es el del par que más lejos llegó en el orden de
    CA2; si ese motivo es `sin_pareja` o `solape_insuficiente` y el tramo viejo mide menos de
    `STRETCH_DISCARD_BELOW_M`, es `tramo_no_significativo` (ADR 0149); si no, en los indicios,
    si el indicio viejo está en `road_covered` (ids anteriores que la red asfaltada del IGN
    cubre, ADR 0151), es `cubierto_por_red_ign`. Ordenado por id de origen."""
    origins = sorted((o for o in old if o.element_id in reviewed), key=lambda o: o.element_id)
    matches: dict[str, list[tuple[TransferElement, float]]] = {}
    failures: dict[str, NoTransferReason] = {}
    by_target: dict[str, list[str]] = {}
    for origin in origins:
        found: list[tuple[TransferElement, float]] = []
        furthest = 0
        for target in new:
            reason, overlap = _pair(collection, origin, target)
            if reason is None:
                found.append((target, overlap))
                by_target.setdefault(target.element_id, []).append(origin.element_id)
            else:
                furthest = max(furthest, _PAIR_CHECKS.index(reason))
        matches[origin.element_id] = found
        failures[origin.element_id] = _PAIR_CHECKS[furthest]
    transfers: list[ReviewTransfer] = []
    no_transfers: list[NoTransfer] = []
    for origin in origins:
        found = matches[origin.element_id]
        if not found:
            reason = failures[origin.element_id]
            if (
                reason in ("sin_pareja", "solape_insuficiente")
                and origin.length_m is not None
                and origin.length_m < STRETCH_DISCARD_BELOW_M
            ):
                reason = "tramo_no_significativo"  # el tramo ya no existe por corto (ADR 0149)
            elif (
                collection == "indicios"
                and reason in ("sin_pareja", "solape_insuficiente")
                and removed_by_crossing(origin, crossings)
            ):
                reason = "retirado_por_cruce"  # lo retiró un cruce con infraestructura (ADR 0150)
            elif (
                collection == "indicios"
                and reason in ("sin_pareja", "solape_insuficiente")
                and origin.indicio in road_covered
            ):
                reason = "cubierto_por_red_ign"  # lo cubre la carretera del IGN (ADR 0151)
            no_transfers.append(NoTransfer(collection, origin.element_id, reason))
            continue
        if len(found) > 1:
            related = tuple(sorted(t.element_id for t, _ in found))
            no_transfers.append(
                NoTransfer(collection, origin.element_id, "ambiguo_varios_destinos", related)
            )
            continue
        ((target, overlap),) = found
        if len(by_target[target.element_id]) > 1:
            no_transfers.append(
                NoTransfer(
                    collection, origin.element_id, "ambiguo_varios_origenes", (target.element_id,)
                )
            )
            continue
        transfers.append(
            ReviewTransfer(
                collection,
                origin.element_id,
                origin.indicio,
                origin.fingerprint,
                target.element_id,
                target.indicio,
                target.fingerprint,
                round(overlap, 3),
            )
        )
    return tuple(transfers), tuple(no_transfers)


def _union_overlap_km(
    interval: tuple[float, float], metres: Sequence[tuple[float, float]]
) -> float:
    """Longitud, en km, de `interval` (km) que cae en la unión de los intervalos `metres`."""
    start, end = interval
    spans = sorted(
        (max(start, a / 1000.0), min(end, b / 1000.0))
        for a, b in metres
        if min(end, b / 1000.0) > max(start, a / 1000.0)
    )
    total = 0.0
    reached = start
    for low, high in spans:
        low = max(low, reached)
        if high > low:
            total += high - low
            reached = high
    return total


def removed_by_crossing(origin: TransferElement, crossings: Sequence[CrossingFootprint]) -> bool:
    """¿Retiró un cruce el tramo viejo? Con eje, si al menos `TRANSFER_MIN_OVERLAP` de su
    longitud cae en los km de cruces de su vía de un indicio que lo lleva en `ids_anteriores` (o
    es el mismo); sin eje, si ese indicio tiene algún cruce y ya no se publica (ADR 0150 §6)."""
    if origin.indicio is None:
        return False
    own = [c for c in crossings if origin.indicio == c.indicio or origin.indicio in c.previous_ids]
    if origin.interval_km is None:
        return any(not c.indicio_published for c in own)
    start, end = origin.interval_km
    if end <= start:
        return False
    km = [pair for c in own if c.route == origin.route for pair in c.km]
    return _union_overlap_km((start, end), km) >= TRANSFER_MIN_OVERLAP * (end - start)


# --- Resolución con traslados ----------------------------------------------------------------


def carry[R](
    transfers: Sequence[ReviewTransfer],
    direct: Mapping[str, Sequence[R]],
    person: Callable[[R], str],
    when: Callable[[R], datetime | None],
    accept: Callable[[R, ReviewTransfer], bool],
    move: Callable[[R, ReviewTransfer], R],
) -> dict[str, list[tuple[R, R]]]:
    """Lo que llega a cada destino por traslado, encadenado en el orden de `transfers`: pares
    (copia sobre el destino, original). En cada origen cuenta, por persona, la decisión más
    reciente entre las directas y las que ya le llegaron (en empate, la directa); viaja solo si
    `accept` la admite."""
    incoming: dict[str, list[tuple[R, R]]] = {}
    for transfer in transfers:
        chosen: dict[str, tuple[R, R]] = {}
        for review in direct.get(transfer.origin_id, ()):
            chosen[github_user_key(person(review))] = (review, review)
        for copy, root in incoming.get(transfer.origin_id, ()):
            key = github_user_key(person(copy))
            current = chosen.get(key)
            if (
                current is None
                or _later(when(copy), when(current[0]))
                # Empate con la directa que este traslado no admite (su huella es la de un
                # criterio anterior) y una copia que sí: gana la copia (mismo id dos veces, #1034).
                or (
                    not _later(when(current[0]), when(copy))
                    and not accept(current[0], transfer)
                    and accept(copy, transfer)
                )
            ):
                chosen[key] = (copy, root)
        for review, root in chosen.values():
            if accept(review, transfer):
                incoming.setdefault(transfer.target_id, []).append((move(review, transfer), root))
    return incoming


def _later(a: datetime | None, b: datetime | None) -> bool:
    return a is not None and (b is None or a > b)


def chain_listed_reasons(
    transfers: Sequence[ReviewTransfer], no_transfers: Iterable[NoTransfer], collection: str
) -> dict[str, str]:
    """Motivo de `sin_traslado` por id de origen, siguiendo la cadena de traslados (#1090): un
    id que algún fichero traslada A → B, con B (o un eslabón posterior) en un `sin_traslado`,
    queda listado con ese motivo. Es la regla de cadena de `transfer_problem`. Un id listado
    directamente conserva su propio motivo."""
    reasons: dict[str, str] = {
        n.origin_id: n.reason for n in no_transfers if n.collection == collection
    }
    return _follow_chain([t for t in transfers if t.collection == collection], reasons)


def _follow_chain(
    transfers: Sequence[ReviewTransfer], reasons: Mapping[str, str]
) -> dict[str, str]:
    onward: dict[str, set[str]] = {}
    for transfer in transfers:
        if transfer.origin_id != transfer.target_id:
            onward.setdefault(transfer.origin_id, set()).add(transfer.target_id)
    found: dict[str, str] = dict(reasons)
    for start in sorted(onward):
        if start in found:
            continue
        seen = {start}
        pending = sorted(onward[start])
        while pending:
            current = pending.pop(0)
            if current in seen:
                continue
            seen.add(current)
            if current in reasons:
                found[start] = reasons[current]
                break
            pending.extend(sorted(onward.get(current, ())))
    return found


def transfer_problem(
    transfers: Sequence[ReviewTransfer],
    present: Mapping[str, str | None],
    origins_with_data: Collection[str],
    listed: Collection[str] = (),
) -> str | None:
    """Motivo fijo (CA6) por el que los traslados de un municipio no valen ante los elementos
    que se van a publicar (`present`: id → indicio), o None. Un destino que no se publica solo
    vale si es origen de un traslado posterior (cadena) o si un traslado posterior lo lista en
    `sin_traslado` (`listed`: huérfana listada, #935; la cadena se corta a la vista, #1034)."""
    # Un mismo id puede volver a ser destino si el traslado posterior sale de él mismo: la
    # huella cambia en cada criterio y el id no (candidatos, ADR 0148 §4; @4 → @5, #1034).
    seen: set[str] = set()
    for transfer in transfers:
        if transfer.target_id in seen and transfer.origin_id != transfer.target_id:
            return TARGET_REPEATED
        seen.add(transfer.target_id)
    for position, transfer in enumerate(transfers):
        earlier = {t.target_id for t in transfers[:position]}
        if transfer.origin_id not in origins_with_data and transfer.origin_id not in earlier:
            return ORIGIN_WITHOUT_REVIEW
        later_transfers = transfers[position + 1 :]
        later = {t.origin_id for t in later_transfers}
        if transfer.target_id in present:
            if present[transfer.target_id] != transfer.target_indicio:
                return TARGET_INDICIO_MISMATCH
        elif transfer.target_id not in later and transfer.target_id not in _follow_chain(
            later_transfers, dict.fromkeys(listed, "")
        ):
            return TARGET_NOT_PUBLISHED
    return None


def count_listed_by_reason(listed: Iterable[tuple[Hashable, str]]) -> tuple[tuple[str, int], ...]:
    """Recuento por motivo de `sin_traslado` de pares (id, motivo): cada id cuenta una vez aunque
    lo hayan revisado varias revisoras. Ordenado por motivo; sin ids (#935)."""
    return tuple(sorted(Counter(reason for _, reason in dict.fromkeys(listed)).items()))

"""Revisión humana de los indicios de franja — historia #534, ADR de #534 (desarrolla los
ADR 0047 y 0068; aplica los ADR 0071, 0087 y 0090).

Las señales de franja (estrechamiento por Catastro, ocupación por SIGPAC) dan un resultado
por **pieza** `via` de la capa de vías pecuarias, medio sobre la pieza entera en el
municipio. El elemento revisable es (municipio, señal, pieza). Una aprobación vale para lo
que vio quien aprobó: la **huella** (`strip_fingerprint`). Si cambia, la aprobación está
**caducada**; si la pieza deja de ser indicio, la revisión queda **huérfana**. La tabla de
resolución (dos revisoras, desempate, transición) es la misma de los candidatos
(`review_resolution`).

La revisión vive en un fichero público de git: los mensajes de error empiezan por
`<señal>/<pieza>` (ya validados y públicos) y nunca repiten el valor rechazado. Solo stdlib.
"""

import hashlib
import json
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, get_args

from parcel_intel.domain.candidate_review import (
    TRANSITION,
    ReviewerRoster,
    is_sha256,
    note_problem,
)
from parcel_intel.domain.geometry import Geometry, TrailShape
from parcel_intel.domain.human_review import github_user_key, is_github_user
from parcel_intel.domain.review_resolution import (
    EffectiveStatus,
    ReviewMode,
    ReviewResolutionError,
    resolve_reviews,
)
from parcel_intel.domain.strip_parcel_sources import Confidence, StripSignalName
from parcel_intel.domain.strip_signals import STRIP_SIGNALS

PIECE_ID_RE = re.compile(r"[0-9A-Z]{7}(,[0-9]+)?(-[0-9]+)?")
"""Id de pieza de la capa derivada de vías pecuarias: `CD_VP` o `CD_VP-k` (CD_VP puede
llevar «,n»)."""

FRACTION_DECIMALS = 3
COORDINATE_DECIMALS = 2
_CONFIDENCES = get_args(Confidence)

StripReviewStatus = Literal["approved", "rejected"]


class InvalidStripReviewError(ValueError):
    """Una revisión de franja no cumple sus invariantes. El mensaje empieza por
    `<señal>/<pieza>` (o «revisión» si no son válidos) y nunca repite el valor rechazado."""


def is_piece_id(value: object) -> bool:
    return isinstance(value, str) and PIECE_ID_RE.fullmatch(value) is not None


@dataclass(frozen=True)
class StripIndicio:
    """Una pieza con resultado `indicio` en una señal de franja."""

    municipality_code: str
    signal: StripSignalName
    method: str
    piece_id: str
    trail_code: str  # CD_VP
    name: str  # nombre de la IDEM, con sufijo de tramo
    trail_type: str  # DS_TIPO
    confidence: Confidence
    fraction: float  # [0, 1]
    geometry: TrailShape  # la pieza, EPSG:25830

    def __post_init__(self) -> None:
        if self.signal not in STRIP_SIGNALS:
            raise InvalidStripReviewError("revisión: señal de franja desconocida")
        if not is_piece_id(self.piece_id):
            raise InvalidStripReviewError("revisión: pieza no cumple el formato de id de pieza")
        if self.confidence not in _CONFIDENCES:
            raise InvalidStripReviewError(f"{self.key}: confianza fuera de las tres bandas")
        if not math.isfinite(self.fraction) or not 0.0 <= self.fraction <= 1.0:
            raise InvalidStripReviewError(f"{self.key}: fracción fuera de [0, 1]")

    @property
    def key(self) -> str:
        return f"{self.signal}/{self.piece_id}"


@dataclass(frozen=True)
class StripReview:
    """Revisión de un indicio tal como la escribió una persona (siempre por revisora)."""

    signal: StripSignalName
    piece_id: str
    status: StripReviewStatus
    reviewed_by: str
    reviewed_at: datetime
    strip_sha256: str | None = None  # 64 hex; obligatoria al aprobar
    review_note: str | None = None  # obligatoria al rechazar

    def __post_init__(self) -> None:
        if self.signal not in STRIP_SIGNALS:
            raise InvalidStripReviewError("revisión: señal de franja desconocida")
        if not is_piece_id(self.piece_id):
            raise InvalidStripReviewError("revisión: pieza no cumple el formato de id de pieza")
        if self.status not in get_args(StripReviewStatus):
            self._fail("estado de revisión desconocido")
        label = "aprobado" if self.status == "approved" else "rechazado"
        if not is_github_user(self.reviewed_by):
            self._fail(f"una revisión {label} necesita reviewed_by (usuario de GitHub)")
        if not isinstance(self.reviewed_at, datetime) or self.reviewed_at.tzinfo is None:
            self._fail(f"una revisión {label} necesita reviewed_at con zona horaria")
        if self.review_note is not None:
            problem = note_problem(self.review_note)
            if problem is not None:
                self._fail(problem)
        if self.strip_sha256 is not None and not is_sha256(self.strip_sha256):
            self._fail("huella_sha256 debe ser 64 hex minúsculas")
        if self.status == "rejected" and self.review_note is None:
            self._fail("una revisión rechazado necesita review_note")
        if self.status == "approved" and self.strip_sha256 is None:
            self._fail("una revisión aprobado necesita huella_sha256 (64 hex minúsculas)")

    @property
    def key(self) -> str:
        return f"{self.signal}/{self.piece_id}"

    @property
    def approved_sha256(self) -> str | None:
        return self.strip_sha256

    def _fail(self, reason: str) -> None:
        raise InvalidStripReviewError(f"{self.key}: {reason}")


@dataclass(frozen=True)
class StripReviewSet:
    """Lo que devuelve el port: las revisiones de un municipio y la política vigente."""

    reviews: tuple[StripReview, ...] = ()
    roster: ReviewerRoster = TRANSITION


def _rounded(value: float, decimals: int) -> float:
    return round(value, decimals) + 0.0  # + 0.0 convierte -0.0 en 0.0


def strip_fingerprint(indicio: StripIndicio) -> str:
    """Huella del indicio (64 hex), algoritmo del ADR de #534 §3.

    Cubre señal, método, municipio, pieza, código, nombre, tipo, banda de confianza,
    fracción a 3 decimales y geometría de la pieza a 0,01 m. Excluye las procedencias
    (fechas y URLs de descarga), las anchuras en metros y el número de parcelas: volver a
    descargar con el mismo resultado no caduca nada."""
    shape = indicio.geometry
    parts = shape.rings if isinstance(shape, Geometry) else shape.lines
    payload = {
        "senal": indicio.signal,
        "metodo": indicio.method,
        "municipio": indicio.municipality_code,
        "pieza": indicio.piece_id,
        "codigo_via": indicio.trail_code,
        "nombre": indicio.name,
        "tipo": indicio.trail_type,
        "confianza": indicio.confidence,
        "fraccion": _rounded(indicio.fraction, FRACTION_DECIMALS),
        "geometria": [
            [[_rounded(x, COORDINATE_DECIMALS), _rounded(y, COORDINATE_DECIMALS)] for x, y in part]
            for part in parts
        ],
    }
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ReviewedStripIndicio:
    indicio: StripIndicio
    fingerprint: str  # la huella actual: la que se copia en huella_sha256 al aprobar
    status: EffectiveStatus
    reviews: tuple[StripReview, ...]  # todas las del indicio
    used: tuple[StripReview, ...]  # las que fijan el estado
    mode: ReviewMode | None  # solo con approved/rejected

    def stale_approvals(self) -> tuple[StripReview, ...]:
        """Aprobaciones de `used` cuya huella no es la actual."""
        return tuple(
            r for r in self.used if r.status == "approved" and r.strip_sha256 != self.fingerprint
        )


@dataclass(frozen=True)
class StripReviewState:
    municipality_code: str
    indicios: tuple[ReviewedStripIndicio, ...]  # por (señal, pieza)
    orphans: tuple[StripReview, ...]  # revisiones sin indicio, por (señal, pieza) y revisora
    roster: ReviewerRoster = TRANSITION

    def stale_keys(self) -> tuple[str, ...]:
        return tuple(i.indicio.key for i in self.indicios if i.status == "stale")

    def disputed_keys(self) -> tuple[str, ...]:
        return tuple(i.indicio.key for i in self.indicios if i.status == "en_disputa")

    def is_current(self) -> bool:
        """Sin aprobaciones caducadas ni revisiones huérfanas (`en_disputa` no caduca)."""
        return not self.stale_keys() and not self.orphans

    def approved(self) -> tuple[StripIndicio, ...]:
        """Los indicios con una aprobación vigente (lo que podrá publicar la hermana)."""
        return tuple(i.indicio for i in self.indicios if i.status == "approved")


class StaleStripApprovalError(Exception):
    """Hay aprobaciones caducadas (cambió la huella) o revisiones huérfanas (la pieza ya
    no es indicio)."""

    def __init__(self, stale_keys: Sequence[str], orphan_keys: Sequence[str]) -> None:
        super().__init__(
            "Revisiones de franjas no vigentes; caducadas: "
            + (", ".join(stale_keys) or "ninguna")
            + "; huérfanas: "
            + (", ".join(orphan_keys) or "ninguna")
        )
        self.stale_keys = tuple(stale_keys)
        self.orphan_keys = tuple(orphan_keys)


def _group(reviews: Sequence[StripReview]) -> dict[str, list[StripReview]]:
    """Agrupa por (señal, pieza): una sola revisión por persona y elemento."""
    by_key: dict[str, list[StripReview]] = {}
    for review in reviews:
        group = by_key.setdefault(review.key, [])
        reviewer = github_user_key(review.reviewed_by)
        if any(github_user_key(r.reviewed_by) == reviewer for r in group):
            raise InvalidStripReviewError(
                f"{review.key}: reviewed_by repetido para el mismo indicio"
            )
        group.append(review)
    return by_key


def reconcile_strips(
    municipality_code: str, indicios: Sequence[StripIndicio], reviews: StripReviewSet
) -> StripReviewState:
    """Cruza los indicios de un municipio con sus revisiones y resuelve el estado de cada
    uno (tabla común). Un indicio repetido, una revisión repetida o un desempate mal
    formado lanzan `InvalidStripReviewError` (mensaje por `<señal>/<pieza>`, sin valores)."""
    keys = [indicio.key for indicio in indicios]
    if len(set(keys)) != len(keys):
        raise InvalidStripReviewError("revisión: indicio repetido en la entrada")
    by_key = _group(reviews.reviews)
    reviewed: list[ReviewedStripIndicio] = []
    for indicio in sorted(indicios, key=lambda i: (i.signal, i.piece_id)):
        fingerprint = strip_fingerprint(indicio)
        found = tuple(by_key.get(indicio.key, ()))
        try:
            status, used, mode = resolve_reviews(found, fingerprint, reviews.roster)
        except ReviewResolutionError as error:
            raise InvalidStripReviewError(f"{indicio.key}: {error}") from error
        reviewed.append(ReviewedStripIndicio(indicio, fingerprint, status, found, used, mode))
    present = set(keys)
    orphans = tuple(
        sorted(
            (r for r in reviews.reviews if r.key not in present),
            key=lambda r: (r.signal, r.piece_id, github_user_key(r.reviewed_by)),
        )
    )
    return StripReviewState(municipality_code, tuple(reviewed), orphans, reviews.roster)


def check_strip_approvals_current(state: StripReviewState) -> None:
    """Lanza `StaleStripApprovalError` si hay caducadas o huérfanas (lo usará la hermana
    de publicación; el listado solo informa)."""
    if not state.is_current():
        raise StaleStripApprovalError(state.stale_keys(), [r.key for r in state.orphans])

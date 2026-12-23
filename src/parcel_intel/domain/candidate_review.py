"""Revisión humana de cada candidato a corte — historia #168, ADR 0047.

Ningún candidato se publica sin que una persona lo haya mirado. Cada revisión
sigue el mecanismo de los trazados históricos (ADR 0043): `propuesto`,
`aprobado` o `rechazado`, con `reviewed_by`, `reviewed_at` y nota. Una
aprobación vale para lo que vio quien aprobó: la **huella** del candidato
(`candidate_fingerprint`). Si la huella cambia con el mismo `candidate_id`, la
aprobación está **caducada**; si el `candidate_id` deja de existir, la revisión
queda **huérfana**.

Doble revisión independiente (historia #237, ADR que enmienda el 0047): cada
revisora escribe su propio fichero; dos aprobaciones vigentes aprueban, dos
rechazos rechazan, una y una dejan el candidato `en_disputa` hasta que un
desempatador de `CANDIDATE_TIEBREAKERS` lo resuelve con una tercera revisión.
Mientras haya menos de dos revisoras activas (`ReviewerRoster`) vale una sola
revisión («revisión simple»).

La revisión vive en un fichero público de git: los mensajes de error nombran
campos y `candidate_id` (ya validados), nunca el valor rechazado. Solo stdlib.
"""

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import Final, Literal, get_args

from parcel_intel.domain.cut_candidate import CutCandidate, MunicipalCutCandidateReport
from parcel_intel.domain.cut_method import stretch_key
from parcel_intel.domain.historic_trail import ReviewStatus
from parcel_intel.domain.human_review import github_user_key, is_github_user
from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.review_resolution import (
    REVIEW_TIEBREAKERS,
    ReviewResolutionError,
)
from parcel_intel.domain.review_resolution import (
    EffectiveStatus as EffectiveStatus,
)
from parcel_intel.domain.review_resolution import (
    ReviewMode as ReviewMode,
)
from parcel_intel.domain.review_resolution import (
    resolve_reviews as resolve_review_table,
)
from parcel_intel.domain.review_transfer import NoTransfer, ReviewTransfer, carry

MAX_NOTE_LENGTH = 500
FINGERPRINT_DECIMALS = 3

CANDIDATE_ID_RE = re.compile(r"[0-9a-f]{16}")
SHA256_RE = re.compile(r"[0-9a-f]{64}")

ReviewOrigin = Literal["heredada", "por_revisora"]  # revision.json | revisiones/<usuario>.json
ManifestImageState = Literal["con_imagenes", "sin_imagenes", "tramo_demasiado_largo"]
ImageAvailability = Literal[
    "con_imagenes", "sin_imagenes", "tramo_demasiado_largo", "no_en_manifiesto", "sin_manifiesto"
]

CandidateQualifier = Literal[
    "desplazado_transitable",
    "acceso_dificil_sin_ocupacion",
    "desdibujado_sin_ocupacion",
]
CANDIDATE_QUALIFIERS: Final[tuple[CandidateQualifier, ...]] = get_args(CandidateQualifier)
"""Calificativos informativos de un rechazo de tramo a verificar (#839, ADR 0156): los tres
informativos de los indicios, en su orden. Se repiten aquí y no se importan de
`indicio_review` (que ya importa este módulo); un test vigila la paridad. Internos: se cuentan
y se listan, no se publican ni entran en la resolución ni en ninguna huella."""


def candidate_qualifiers_problem(qualifiers: object, rejected: bool) -> str | None:
    """Motivo fijo (sin valores) por el que una lista de calificativos de tramo no vale, o
    None: solo con un rechazo, valores de la lista cerrada, sin repetidos y en el orden de
    `CANDIDATE_QUALIFIERS`. Mismo esqueleto que `qualifiers_problem` de los indicios."""
    if not isinstance(qualifiers, tuple):
        return "calificativos debe ser una lista"
    if not qualifiers:
        return None
    if not rejected:
        return "calificativos solo con una revisión rechazado"
    if any(not isinstance(q, str) or q not in CANDIDATE_QUALIFIERS for q in qualifiers):
        return "calificativo fuera de la lista cerrada"
    if len(set(qualifiers)) != len(qualifiers):
        return "calificativo repetido"
    if list(qualifiers) != sorted(qualifiers, key=CANDIDATE_QUALIFIERS.index):
        return "calificativos fuera de orden"
    return None


CANDIDATE_TIEBREAKERS: frozenset[str] = REVIEW_TIEBREAKERS
"""Desempatadores (ADR de #237, §Desempate), como claves de `github_user_key`. Es la
misma lista que usa la revisión de franjas (#534). Cambiarla exige tocar el ADR: un test
comprueba que son el mismo conjunto (CA15)."""


class InvalidCandidateReviewError(ValueError):
    """Una revisión no cumple sus invariantes. El mensaje empieza por el
    `candidate_id` (o «revisión» si el id no es válido) y nunca repite el valor
    rechazado."""


def is_candidate_id(value: object) -> bool:
    return isinstance(value, str) and CANDIDATE_ID_RE.fullmatch(value) is not None


def is_sha256(value: object) -> bool:
    return isinstance(value, str) and SHA256_RE.fullmatch(value) is not None


def note_problem(note: object) -> str | None:
    """Motivo por el que una `review_note` no vale, o `None` si vale. El motivo no
    cita el texto ni la palabra que lo rechaza."""
    if not isinstance(note, str) or not note.strip():
        return "review_note debe ser texto no vacío"
    if len(note) > MAX_NOTE_LENGTH:
        return f"review_note pasa de {MAX_NOTE_LENGTH} caracteres"
    if CADASTRAL_REFERENCE_RE.search(note) or PARCEL_LOCATOR_RE.search(note):
        return "review_note contiene una referencia catastral o un localizador de parcela"
    if banned_words_in(note):
        return "review_note contiene palabras vetadas"
    return None


PROVISIONAL_REVIEW_MARKS = ("de prueba", "provisional")


def is_provisional_review(note: str | None) -> bool:
    """La `review_note` lleva la marca de una revisión de prueba (historia #192): la
    subcadena «de prueba» o «provisional», sin distinguir mayúsculas."""
    if note is None:
        return False
    lowered = note.casefold()
    return any(mark in lowered for mark in PROVISIONAL_REVIEW_MARKS)


@dataclass(frozen=True)
class CandidateReview:
    """Revisión de un candidato tal como la escribió una persona."""

    candidate_id: str  # ^[0-9a-f]{16}$
    status: ReviewStatus
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    review_note: str | None = None
    candidate_sha256: str | None = None  # ^[0-9a-f]{64}$
    origin: ReviewOrigin = "heredada"  # #237: de revision.json o de revisiones/<usuario>.json
    # Calificativos informativos de un rechazo (#839, ADR 0156); al final, con defecto
    # (lección de #463). Solo en revisiones por revisora: revision.json no cambia de formato.
    qualifiers: tuple[CandidateQualifier, ...] = ()

    def __post_init__(self) -> None:
        if not is_candidate_id(self.candidate_id):
            raise InvalidCandidateReviewError("revisión: candidate_id no cumple ^[0-9a-f]{16}$")
        if self.status not in get_args(ReviewStatus):
            self._fail("estado de revisión desconocido")
        if self.origin not in get_args(ReviewOrigin):
            self._fail("origen de revisión desconocido")
        problem = candidate_qualifiers_problem(self.qualifiers, self.status == "rejected")
        if problem is not None:
            self._fail(problem)
        if self.qualifiers and self.origin != "por_revisora":
            self._fail("calificativos solo en una revisión por revisora")
        if self.origin == "por_revisora" and self.status == "proposed":
            self._fail("una revisión por revisora no puede ser propuesto")
        if self.review_note is not None:
            problem = note_problem(self.review_note)
            if problem is not None:
                self._fail(problem)
        if self.status == "proposed":
            if (
                self.reviewed_by is not None
                or self.reviewed_at is not None
                or self.candidate_sha256 is not None
            ):
                self._fail(
                    "una revisión propuesto no puede llevar reviewed_by, reviewed_at "
                    "ni candidate_sha256"
                )
            return
        label = "aprobado" if self.status == "approved" else "rechazado"
        if not is_github_user(self.reviewed_by):
            self._fail(f"una revisión {label} necesita reviewed_by (usuario de GitHub)")
        if not isinstance(self.reviewed_at, datetime) or self.reviewed_at.tzinfo is None:
            self._fail(f"una revisión {label} necesita reviewed_at con zona horaria")
        if self.candidate_sha256 is not None and not is_sha256(self.candidate_sha256):
            self._fail("candidate_sha256 debe ser 64 hex minúsculas")
        if self.status == "rejected" and self.review_note is None:
            self._fail("una revisión rechazado necesita review_note")
        if self.status == "approved" and self.candidate_sha256 is None:
            self._fail("una revisión aprobado necesita candidate_sha256 (64 hex minúsculas)")

    @property
    def approved_sha256(self) -> str | None:
        """La huella que copió quien aprobó (la ve la tabla común de resolución)."""
        return self.candidate_sha256

    def _fail(self, reason: str) -> None:
        raise InvalidCandidateReviewError(f"{self.candidate_id}: {reason}")


def _number(value: float) -> float:
    return round(value, FINGERPRINT_DECIMALS) + 0.0


def candidate_fingerprint(candidate: CutCandidate) -> str:
    """Huella del candidato (64 hex), algoritmo del ADR 0047 §3.

    Cubre lo que el `candidate_id` no cubre y que juzga quien revisa: sujeto y fecha
    de su dato, condiciones, señales, confianza y evidencia. Excluye la procedencia
    (fechas y URLs de consulta) y los `discrepancy_ids`."""
    source = candidate.subject.source
    signals = sorted(candidate.signals, key=lambda s: s.signal.identifier)
    payload = {
        "candidato": candidate.candidate_id,
        "metodo": [candidate.method.identifier, candidate.method.version],
        "municipio": candidate.municipality_code,
        "sujeto": [
            source.kind,
            candidate.subject.trail_id,
            source.data_date.isoformat() if source.data_date is not None else None,
        ],
        "tramo": stretch_key(candidate.stretch),
        "condiciones": list(candidate.conditions),
        "senales": [
            [
                s.signal.identifier,
                s.signal.version,
                s.signal.condition,
                _number(s.support_fraction),
                _number(s.no_data_fraction),
            ]
            for s in signals
        ],
        "confianza": _number(candidate.confidence),
        "evidencia": [[m.name, _number(m.value), m.unit] for m in candidate.evidence],
    }
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ReviewerRoster:
    """Revisoras activas (`curated/candidatos/revisoras.json`, #237). Vacía = transición.

    Solo fija el régimen: con dos o más, la doble revisión es obligatoria. Una revisión
    de alguien que no está en la lista se acepta igual. `effective_from` es informativa:
    el régimen rige desde que se fusiona el fichero (el dominio no lee el reloj)."""

    reviewers: tuple[str, ...] = ()  # usuarios de GitHub, en el orden del fichero
    effective_from: date | None = None  # vigente_desde

    def __post_init__(self) -> None:
        if not isinstance(self.reviewers, tuple):
            raise InvalidCandidateReviewError("revisoras: debe ser una lista de usuarios")
        seen: set[str] = set()
        for position, user in enumerate(self.reviewers, start=1):
            if not is_github_user(user):
                raise InvalidCandidateReviewError(
                    f"revisoras: la revisora {position} no es un usuario de GitHub válido"
                )
            key = github_user_key(user)
            if key in seen:
                raise InvalidCandidateReviewError(
                    f"revisoras: la revisora {position} está repetida (sin distinguir mayúsculas)"
                )
            seen.add(key)
        if self.effective_from is not None and (
            not isinstance(self.effective_from, date) or isinstance(self.effective_from, datetime)
        ):
            raise InvalidCandidateReviewError("revisoras: vigente_desde debe ser una fecha")

    def double_required(self) -> bool:
        return len(self.reviewers) >= 2


TRANSITION = ReviewerRoster()
"""Política de transición: vale una sola revisión («revisión simple»)."""


@dataclass(frozen=True)
class CandidateReviewSet:
    """Lo que devuelve el port: las revisiones de un municipio y la política vigente."""

    reviews: tuple[CandidateReview, ...] = ()
    roster: ReviewerRoster = TRANSITION
    # Traslados de `curated/candidatos/<ine>/traslados/` en orden de fichero (#847, ADR 0148);
    # al final, con defecto (lección de #463).
    transfers: tuple[ReviewTransfer, ...] = ()
    # `sin_traslado` de esos mismos ficheros: orígenes que el traslado listó con su motivo.
    no_transfers: tuple[NoTransfer, ...] = ()


@dataclass(frozen=True)
class ReviewedCandidate:
    candidate: CutCandidate
    fingerprint: str  # la huella actual: la que se copia en candidate_sha256 al aprobar
    status: EffectiveStatus
    reviews: tuple[CandidateReview, ...]  # todas las del candidato, incluidas las propuestas
    used: tuple[CandidateReview, ...]  # las que fijan el estado (tabla de #237)
    mode: ReviewMode | None  # solo con approved/rejected; None en el resto

    @property
    def qualifiers(self) -> tuple[CandidateQualifier, ...]:
        """Con estado `rejected`, la unión de los calificativos de los rechazos de `used`, en el
        orden de CANDIDATE_QUALIFIERS (#839); en cualquier otro estado, vacío."""
        if self.status != "rejected":
            return ()
        found = {q for r in self.used if r.status == "rejected" for q in r.qualifiers}
        return tuple(q for q in CANDIDATE_QUALIFIERS if q in found)

    def stale_approvals(self) -> tuple[CandidateReview, ...]:
        """Aprobaciones de `used` cuya `candidate_sha256` no es la huella actual."""
        return tuple(
            r
            for r in self.used
            if r.status == "approved" and r.candidate_sha256 != self.fingerprint
        )


@dataclass(frozen=True)
class CandidateReviewState:
    municipality_code: str
    candidates: tuple[ReviewedCandidate, ...]  # por candidate_id
    orphans: tuple[CandidateReview, ...]  # revisiones sin candidato, por candidate_id y revisora
    roster: ReviewerRoster = TRANSITION
    no_transfers: tuple[NoTransfer, ...] = ()  # sin_traslado de los traslados del municipio

    def listed_orphans(self) -> tuple[tuple[CandidateReview, str], ...]:
        """Huérfanas cuyo id figura en un `sin_traslado` (ADR 0148 §4, enmienda de 2026-12-23),
        con su motivo cerrado: el candidato ya no existe y el traslado lo dejó listado."""
        reasons = {n.origin_id: n.reason for n in self.no_transfers}
        return tuple(
            (r, reasons[r.candidate_id]) for r in self.orphans if r.candidate_id in reasons
        )

    def blocking_orphans(self) -> tuple[CandidateReview, ...]:
        """Huérfanas que ningún `sin_traslado` explica: bloquean la publicación."""
        listed = {n.origin_id for n in self.no_transfers}
        return tuple(r for r in self.orphans if r.candidate_id not in listed)

    def stale_ids(self) -> tuple[str, ...]:
        return tuple(c.candidate.candidate_id for c in self.candidates if c.status == "stale")

    def disputed_ids(self) -> tuple[str, ...]:
        return tuple(c.candidate.candidate_id for c in self.candidates if c.status == "en_disputa")

    def is_current(self) -> bool:
        """Sin aprobaciones caducadas ni huérfanas sin explicar (`en_disputa` no caduca)."""
        return not self.stale_ids() and not self.blocking_orphans()

    def approved(self) -> tuple[CutCandidate, ...]:
        """Los candidatos con una aprobación vigente (lo que podrá publicar #170)."""
        return tuple(c.candidate for c in self.candidates if c.status == "approved")

    def with_qualifier(self, qualifier: CandidateQualifier) -> tuple[str, ...]:
        """`candidate_id` rechazados con ese calificativo en las revisiones que fijan el estado,
        ordenados (#839). Solo lectura: no publica nada."""
        return tuple(c.candidate.candidate_id for c in self.candidates if qualifier in c.qualifiers)

    def count_qualifier(self, qualifier: CandidateQualifier) -> int:
        return len(self.with_qualifier(qualifier))


class StaleCandidateApprovalError(Exception):
    """Hay aprobaciones caducadas (cambió la huella) o revisiones huérfanas (el
    candidato ya no existe): análogo a `StaleApprovalError` (ADR 0043)."""

    def __init__(self, stale_ids: Sequence[str], orphan_ids: Sequence[str]) -> None:
        super().__init__(
            "Revisiones de candidatos no vigentes; caducadas: "
            + (", ".join(stale_ids) or "ninguna")
            + "; huérfanas: "
            + (", ".join(orphan_ids) or "ninguna")
        )
        self.stale_ids = tuple(stale_ids)
        self.orphan_ids = tuple(orphan_ids)


_Resolution = tuple[EffectiveStatus, tuple[CandidateReview, ...], ReviewMode | None]


def _reviewer_key(review: CandidateReview) -> str:
    return github_user_key(review.reviewed_by or "")


def _resolve(
    candidate_id: str,
    reviews: Sequence[CandidateReview],
    fingerprint: str,
    roster: ReviewerRoster,
) -> _Resolution:
    """Tabla de resolución común (`resolve_review_table`, #534; antes de #237 §1). Los
    motivos de la tabla se envuelven con el `candidate_id`: mismos mensajes que antes."""
    try:
        return resolve_review_table(reviews, fingerprint, roster)
    except ReviewResolutionError as error:
        raise InvalidCandidateReviewError(f"{candidate_id}: {error}") from error


def _group(reviews: Sequence[CandidateReview]) -> dict[str, list[CandidateReview]]:
    """Agrupa por `candidate_id` con las validaciones de conjunto: una sola revisión
    heredada por candidato y una sola revisión por persona y candidato."""
    by_id: dict[str, list[CandidateReview]] = {}
    for review in reviews:
        group = by_id.setdefault(review.candidate_id, [])
        if review.origin == "heredada" and any(r.origin == "heredada" for r in group):
            raise InvalidCandidateReviewError(f"{review.candidate_id}: candidate_id repetido")
        if review.reviewed_by is not None and any(
            r.reviewed_by is not None and _reviewer_key(r) == _reviewer_key(review) for r in group
        ):
            raise InvalidCandidateReviewError(
                f"{review.candidate_id}: reviewed_by repetido para el mismo candidato"
            )
        group.append(review)
    return by_id


@dataclass(frozen=True)
class CandidateFingerprints:
    """Lo único que `reconcile` usa de los candidatos de un municipio: su id y su huella
    (historia #708, ADR 0127). Pares `(candidate_id, sha256)` ordenados por id, sin repetir."""

    municipality_code: str
    entries: tuple[tuple[str, str], ...]

    def __post_init__(self) -> None:
        ids = [candidate_id for candidate_id, _ in self.entries]
        if ids != sorted(ids) or len(set(ids)) != len(ids):
            raise InvalidCandidateReviewError("huellas de candidatos: ids repetidos o sin ordenar")
        for candidate_id, sha256 in self.entries:
            if not is_candidate_id(candidate_id):
                raise InvalidCandidateReviewError("huellas de candidatos: candidate_id no válido")
            if not is_sha256(sha256):
                raise InvalidCandidateReviewError(f"{candidate_id}: huella de candidato no válida")

    def as_dict(self) -> dict[str, str]:
        return dict(self.entries)


def fingerprints_of(report: MunicipalCutCandidateReport) -> CandidateFingerprints:
    return CandidateFingerprints(
        report.municipality_code,
        tuple(sorted((c.candidate_id, candidate_fingerprint(c)) for c in report.candidates)),
    )


@dataclass(frozen=True)
class ResolvedCandidate:
    candidate_id: str
    fingerprint: str
    status: EffectiveStatus
    mode: ReviewMode | None


@dataclass(frozen=True)
class _Resolved:
    candidate_id: str
    fingerprint: str
    status: EffectiveStatus
    reviews: tuple[CandidateReview, ...]
    used: tuple[CandidateReview, ...]
    mode: ReviewMode | None


def _as_review_set(
    reviews: CandidateReviewSet | Sequence[CandidateReview],
) -> CandidateReviewSet:
    return (
        reviews if isinstance(reviews, CandidateReviewSet) else CandidateReviewSet(tuple(reviews))
    )


def _accept(review: CandidateReview, transfer: ReviewTransfer) -> bool:
    """Viaja una decisión: un rechazo siempre; una aprobación solo con la huella del origen.
    Una `propuesto` no es una decisión y no viaja."""
    if transfer.collection != "candidatos" or review.status == "proposed":
        return False
    return review.status == "rejected" or review.candidate_sha256 == transfer.origin_fingerprint


def _move(review: CandidateReview, transfer: ReviewTransfer) -> CandidateReview:
    """La revisión entera sobre el destino (todos sus campos, también los que añadan historias
    posteriores): solo cambian el id y la huella."""
    return replace(
        review, candidate_id=transfer.target_id, candidate_sha256=transfer.target_fingerprint
    )


def transferred_candidate_reviews(
    review_set: CandidateReviewSet,
) -> dict[str, list[tuple[CandidateReview, CandidateReview]]]:
    """Por candidato de destino, las revisiones que le llegan por traslado: (copia, original)."""
    transfers = tuple(t for t in review_set.transfers if t.collection == "candidatos")
    if not transfers:
        return {}
    return carry(
        transfers,
        _group(review_set.reviews),
        _reviewer_key,
        lambda r: r.reviewed_at,
        _accept,
        _move,
    )


def _with_transferred(
    direct: Sequence[CandidateReview], copies: Sequence[CandidateReview]
) -> tuple[CandidateReview, ...]:
    """Por persona, la decisión más reciente entre las directas y las trasladadas; en empate,
    la directa. Las `propuesto` directas se quedan."""
    chosen: dict[str, CandidateReview] = {}
    proposals: list[CandidateReview] = []
    for review in direct:
        if review.reviewed_by is None:
            proposals.append(review)
        else:
            chosen[_reviewer_key(review)] = review
    for review in copies:
        key = _reviewer_key(review)
        current = chosen.get(key)
        if (
            current is None
            or (
                review.reviewed_at is not None
                and current.reviewed_at is not None
                and review.reviewed_at > current.reviewed_at
            )
            # Traslado con el mismo id (ADR 0148 §4, 2026-12-23): la copia es la propia directa
            # con la huella nueva; la directa caducada no debe ganar el empate.
            or replace(current, candidate_sha256=review.candidate_sha256) == review
        ):
            chosen[key] = review
    return tuple(proposals) + tuple(chosen.values())


def _resolve_all(
    pairs: Sequence[tuple[str, str]], review_set: CandidateReviewSet
) -> tuple[tuple[_Resolved, ...], tuple[CandidateReview, ...]]:
    """Núcleo común de `reconcile` y `resolve_reviews`: por candidato (ordenado por id), su
    huella, estado, revisiones y modalidad; y las revisiones huérfanas. Las que llegan por
    traslado (#847, ADR 0148) se resuelven sobre el destino y no son huérfanas."""
    by_id = _group(review_set.reviews)
    incoming = transferred_candidate_reviews(review_set)
    carried: set[int] = set()
    resolved: list[_Resolved] = []
    for candidate_id, fingerprint in sorted(pairs, key=lambda pair: pair[0]):
        found = tuple(by_id.get(candidate_id, ()))
        arrived = incoming.get(candidate_id, ())
        if arrived:
            carried.update(id(root) for _, root in arrived)
            found = _with_transferred(found, [copy for copy, _ in arrived])
        status, used, mode = _resolve(candidate_id, found, fingerprint, review_set.roster)
        resolved.append(_Resolved(candidate_id, fingerprint, status, found, used, mode))
    present = {candidate_id for candidate_id, _ in pairs}
    orphans = tuple(
        sorted(
            (
                r
                for r in review_set.reviews
                if r.candidate_id not in present and id(r) not in carried
            ),
            key=lambda r: (r.candidate_id, _reviewer_key(r)),
        )
    )
    return tuple(resolved), orphans


def resolve_reviews(
    fingerprints: CandidateFingerprints,
    reviews: CandidateReviewSet | Sequence[CandidateReview],
) -> tuple[ResolvedCandidate, ...]:
    """Como `reconcile`, pero solo con ids y huellas (historia #708): el mismo bucle y las
    mismas `InvalidCandidateReviewError`, sin los candidatos enteros."""
    resolved, _ = _resolve_all(fingerprints.entries, _as_review_set(reviews))
    return tuple(
        ResolvedCandidate(r.candidate_id, r.fingerprint, r.status, r.mode) for r in resolved
    )


def reconcile(
    report: MunicipalCutCandidateReport,
    reviews: CandidateReviewSet | Sequence[CandidateReview],
) -> CandidateReviewState:
    """Cruza los candidatos de un municipio con sus revisiones y resuelve el estado de
    cada uno (tabla de #237). Una secuencia suelta equivale a
    `CandidateReviewSet(tuple(reviews), TRANSITION)`: así las llamadas de #168, #170 y
    #172 siguen igual. Una revisión repetida o un desempate mal formado lanzan
    `InvalidCandidateReviewError` (mensaje por `candidate_id`, sin valores)."""
    review_set = _as_review_set(reviews)
    by_candidate = {c.candidate_id: c for c in report.candidates}
    pairs = [(c.candidate_id, candidate_fingerprint(c)) for c in report.candidates]
    resolved, orphans = _resolve_all(pairs, review_set)
    reviewed = tuple(
        ReviewedCandidate(
            by_candidate[r.candidate_id], r.fingerprint, r.status, r.reviews, r.used, r.mode
        )
        for r in resolved
    )
    return CandidateReviewState(
        report.municipality_code, reviewed, orphans, review_set.roster, review_set.no_transfers
    )


def check_candidate_approvals_current(state: CandidateReviewState) -> None:
    """Lanza `StaleCandidateApprovalError` si hay caducadas o huérfanas que ningún `sin_traslado`
    explica (lo usará #170 antes de publicar; el listado solo informa)."""
    blocking = state.blocking_orphans()
    if state.stale_ids() or blocking:
        raise StaleCandidateApprovalError(state.stale_ids(), [r.candidate_id for r in blocking])

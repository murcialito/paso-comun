"""Revisión humana de los indicios publicados — historia #565, ADR de #513 (§6, §7, §9 y §10),
que aplica el patrón de #534 (`strip_review`) y la tabla común `review_resolution`.

El elemento revisable es la feature publicada de `site/datos/discrepancias/<ine>.geojson`
(`tramo_id`). Una aprobación vale para lo que vio quien aprobó: la **huella**
(`indicio_fingerprint`, `huella_indicio@1`). Si cambia, la aprobación está **caducada**; si el
tramo ya no está publicado, la revisión queda **huérfana** con un motivo cerrado. Solo pasa a
otro tramo por un traslado explícito de `curated/indicios/<ine>/traslados/` (historia #847,
ADR 0148): la revisión original no cambia y se presenta sobre el tramo de destino.

La revisión vive en un fichero público de git: los mensajes de error empiezan por el `tramo_id`
(ya validado con `TRAMO_ID_RE`) y nunca repiten el valor rechazado. Solo stdlib.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Final, Literal, get_args

from parcel_intel.domain.candidate_review import (
    TRANSITION,
    ReviewerRoster,
    is_sha256,
    note_problem,
)
from parcel_intel.domain.human_review import github_user_key, is_github_user
from parcel_intel.domain.indicio_package import (
    TRAMO_ID_RE,
    ReviewableIndicio,
    indicio_fingerprint,
)
from parcel_intel.domain.review_resolution import (
    EffectiveStatus,
    ReviewMode,
    ReviewResolutionError,
    resolve_reviews,
)
from parcel_intel.domain.review_transfer import (
    NoTransfer,
    ReviewTransfer,
    carry,
    chain_listed_reasons,
)

IndicioReviewStatus = Literal["approved", "rejected"]
OrphanReason = Literal["tramo_sustituido", "id_anterior", "indicio_retirado"]

ORPHAN_REASONS: Final[tuple[str, ...]] = get_args(OrphanReason)

IndicioQualifier = Literal[
    "estrechamiento_requiere_deslinde",
    "desplazado_transitable",
    "acceso_dificil_sin_ocupacion",
    "desdibujado_sin_ocupacion",
]
INDICIO_QUALIFIERS: Final[tuple[IndicioQualifier, ...]] = get_args(IndicioQualifier)
"""Lista cerrada de calificativos de una aprobación de indicio (#760, #820, ADR 0134 §7).
Internos: se cuentan y se listan, no se publican ni entran en ninguna huella."""

INFORMATIVE_QUALIFIERS: Final[frozenset[IndicioQualifier]] = frozenset(
    ("desplazado_transitable", "acceso_dificil_sin_ocupacion", "desdibujado_sin_ocupacion")
)
"""Calificativos informativos (#820): el tramo no corta el paso ni lo ocupa nadie; prioridad
baja en las listas internas, la cola de revisión y el dossier. Solo ordenan."""

IndicioRejectionReason = Literal[
    "cruce_de_cauce",
    "via_o_carretera",
    "camino_desplazado",
    "tramos_solapados",
    "trozo_corto_o_artefacto",
    "zona_edificada_o_urbana",
    "trazado_no_coincide",
    "otro",
]
INDICIO_REJECTION_REASONS: Final[tuple[IndicioRejectionReason, ...]] = get_args(
    IndicioRejectionReason
)
"""Lista cerrada de motivos de un rechazo de indicio (#1047, patrón del ADR 0156): la aprueba el
fundador y cada motivo nuevo exige una historia. Interno: se cuenta, no se publica ni entra en
ninguna huella. Es una copia de `MOTIVOS_RECHAZO_INDICIOS` de `colecciones.js` (un test las
compara). Nunca texto libre."""


def rejection_reason_problem(reason: object, rejected: bool) -> str | None:
    """Motivo fijo (sin valores) por el que un motivo de rechazo no vale, o None: `None` es
    «sin motivo» (los rechazos anteriores a #1047 no lo llevan); si lo hay, solo con un
    rechazo y de la lista cerrada."""
    if reason is None:
        return None
    if not rejected:
        return "motivo solo con una revisión rechazado"
    if not isinstance(reason, str) or reason not in INDICIO_REJECTION_REASONS:
        return "motivo fuera de la lista cerrada"
    return None


def qualifiers_problem(qualifiers: object, approved: bool) -> str | None:
    """Motivo fijo (sin valores) por el que una lista de calificativos no vale, o None: solo
    con una aprobación, valores de la lista cerrada, sin repetidos y en el orden de
    `INDICIO_QUALIFIERS`."""
    if not isinstance(qualifiers, tuple):
        return "calificativos debe ser una lista"
    if not qualifiers:
        return None
    if not approved:
        return "calificativos solo con una revisión aprobado"
    if any(not isinstance(q, str) or q not in INDICIO_QUALIFIERS for q in qualifiers):
        return "calificativo fuera de la lista cerrada"
    if len(set(qualifiers)) != len(qualifiers):
        return "calificativo repetido"
    if list(qualifiers) != sorted(qualifiers, key=INDICIO_QUALIFIERS.index):
        return "calificativos fuera de orden"
    return None


class InvalidIndicioReviewError(ValueError):
    """Una revisión de indicio no cumple sus invariantes. El mensaje empieza por el `tramo_id`
    (o «revisión» si no es válido) y nunca repite el valor rechazado."""


def is_tramo_id(value: object) -> bool:
    return isinstance(value, str) and TRAMO_ID_RE.fullmatch(value) is not None


@dataclass(frozen=True)
class IndicioReview:
    """Revisión de un tramo tal como la escribió una persona (siempre por revisora)."""

    tramo_id: str
    indicio: str
    status: IndicioReviewStatus
    reviewed_by: str
    reviewed_at: datetime
    indicio_sha256: str | None = None  # 64 hex; obligatoria al aprobar
    review_note: str | None = None  # obligatoria al rechazar
    # Calificativos de una aprobación (#760, ADR 0134 §7); al final, con defecto (lección #463).
    qualifiers: tuple[IndicioQualifier, ...] = ()
    # Motivo de lista cerrada de un rechazo (#1047); `None` en los rechazos anteriores.
    rejection_reason: IndicioRejectionReason | None = None

    def __post_init__(self) -> None:
        if not is_tramo_id(self.tramo_id):
            raise InvalidIndicioReviewError("revisión: tramo no cumple el formato de id de tramo")
        if not is_tramo_id(self.indicio):
            raise InvalidIndicioReviewError(f"{self.tramo_id}: indicio no cumple el formato de id")
        if self.status not in get_args(IndicioReviewStatus):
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
        if self.indicio_sha256 is not None and not is_sha256(self.indicio_sha256):
            self._fail("huella_sha256 debe ser 64 hex minúsculas")
        if self.status == "rejected" and self.review_note is None:
            self._fail("una revisión rechazado necesita review_note")
        if self.status == "approved" and self.indicio_sha256 is None:
            self._fail("una revisión aprobado necesita huella_sha256 (64 hex minúsculas)")
        problem = qualifiers_problem(self.qualifiers, self.status == "approved")
        if problem is not None:
            self._fail(problem)
        problem = rejection_reason_problem(self.rejection_reason, self.status == "rejected")
        if problem is not None:
            self._fail(problem)

    @property
    def approved_sha256(self) -> str | None:
        return self.indicio_sha256

    def _fail(self, reason: str) -> None:
        raise InvalidIndicioReviewError(f"{self.tramo_id}: {reason}")


@dataclass(frozen=True)
class IndicioReviewSet:
    """Lo que devuelve el port: las revisiones de un municipio y la política vigente."""

    reviews: tuple[IndicioReview, ...] = ()
    roster: ReviewerRoster = TRANSITION
    # Traslados de `curated/indicios/<ine>/traslados/` en orden de fichero (#847, ADR 0148); al
    # final, con defecto (lección de #463).
    transfers: tuple[ReviewTransfer, ...] = ()
    # `sin_traslado` de esos mismos ficheros: orígenes que el traslado listó con su motivo.
    no_transfers: tuple[NoTransfer, ...] = ()


@dataclass(frozen=True)
class ReviewedIndicio:
    item: ReviewableIndicio
    label: str  # rótulo del tramo, o el motivo si no tiene eje
    fingerprint: str  # la huella actual: la que se copia en huella_sha256 al aprobar
    status: EffectiveStatus
    reviews: tuple[IndicioReview, ...]  # todas las del tramo
    used: tuple[IndicioReview, ...]  # las que fijan el estado
    mode: ReviewMode | None  # solo con approved/rejected
    # Rechazos heredados de un tramo de origen de una feature unida que entran en `reviews`
    # (#759, ADR 0133 §6).
    inherited: tuple[IndicioReview, ...] = ()
    # Otro origen tiene una aprobación con su huella de origen (#759, ADR 0133 §7, CA12).
    origin_conflict: bool = False
    # Revisiones que llegan por traslado (#847, ADR 0148), ya sobre este tramo; entran en
    # `reviews`. Solo para la ficha interna y el informe.
    transferred: tuple[IndicioReview, ...] = ()

    @property
    def tramo_id(self) -> str:
        return self.item.tramo_id

    @property
    def is_low_priority(self) -> bool:
        """Lleva algún calificativo informativo vigente (#820): va al final de las listas."""
        return any(q in INFORMATIVE_QUALIFIERS for q in self.qualifiers)

    @property
    def qualifiers(self) -> tuple[IndicioQualifier, ...]:
        """Unión, en el orden de INDICIO_QUALIFIERS, de los calificativos de las aprobaciones de
        `used` con la huella actual. Vacío si el estado no es `approved`. Una aprobación
        caducada no cuenta."""
        if self.status != "approved":
            return ()
        found = {
            q
            for r in self.used
            if r.status == "approved" and r.indicio_sha256 == self.fingerprint
            for q in r.qualifiers
        }
        return tuple(q for q in get_args(IndicioQualifier) if q in found)

    def stale_approvals(self) -> tuple[IndicioReview, ...]:
        """Aprobaciones de `used` cuya huella no es la actual."""
        return tuple(
            r for r in self.used if r.status == "approved" and r.indicio_sha256 != self.fingerprint
        )


@dataclass(frozen=True)
class IndicioOrphan:
    review: IndicioReview
    reason: OrphanReason
    related: tuple[str, ...] = ()  # `tramo_id` actuales relacionados (en el orden publicado)


@dataclass(frozen=True)
class IndicioReviewState:
    municipality_code: str
    indicios: tuple[ReviewedIndicio, ...]  # en el orden del fichero publicado
    orphans: tuple[IndicioOrphan, ...]  # por tramo y revisora
    roster: ReviewerRoster = TRANSITION
    no_transfers: tuple[NoTransfer, ...] = ()  # sin_traslado de los traslados del municipio
    transfers: tuple[ReviewTransfer, ...] = ()  # traslados del municipio (cadena, #1090)

    def _listed(self) -> dict[str, str]:
        return chain_listed_reasons(self.transfers, self.no_transfers, "indicios")

    def stale_ids(self) -> tuple[str, ...]:
        return tuple(i.tramo_id for i in self.indicios if i.status == "stale")

    def listed_orphans(self) -> tuple[tuple[IndicioOrphan, str], ...]:
        """Huérfanas cuyo `tramo_id` figura en un `sin_traslado` (ADR 0148 §4, enmienda de
        2026-12-23, ampliada en #935), con su motivo cerrado."""
        reasons = self._listed()
        return tuple(
            (o, reasons[o.review.tramo_id]) for o in self.orphans if o.review.tramo_id in reasons
        )

    def blocking_orphans(self) -> tuple[IndicioOrphan, ...]:
        """Huérfanas que ningún `sin_traslado` explica: hacen fallar la comprobación."""
        listed = self._listed()
        return tuple(o for o in self.orphans if o.review.tramo_id not in listed)

    def is_current(self) -> bool:
        """Sin aprobaciones caducadas ni huérfanas sin explicar (`en_disputa` no caduca)."""
        return not self.stale_ids() and not self.blocking_orphans()

    def by_priority(self) -> tuple[ReviewedIndicio, ...]:
        """Orden de las listas internas (#820): los tramos con calificativo informativo vigente
        al final; el resto, y el orden relativo dentro de cada grupo, como el publicado."""
        return tuple(i for i in self.indicios if not i.is_low_priority) + tuple(
            i for i in self.indicios if i.is_low_priority
        )

    def with_qualifier(self, qualifier: IndicioQualifier) -> tuple[ReviewedIndicio, ...]:
        """Tramos aprobados con ese calificativo vigente, en el orden publicado (#760)."""
        return tuple(i for i in self.indicios if qualifier in i.qualifiers)

    def count_qualifier(self, qualifier: IndicioQualifier) -> int:
        return len(self.with_qualifier(qualifier))


def _label(item: ReviewableIndicio) -> str:
    block = item.feature.properties.get("tramo")
    if not isinstance(block, dict):
        return "-"
    label = block.get("rotulo")
    if isinstance(label, str) and label:
        return label
    reason = block.get("motivo")
    if isinstance(reason, str) and reason:
        detail = block.get("detalle")
        return f"sin eje: {reason}" + (f" ({detail})" if isinstance(detail, str) and detail else "")
    return "-"


def _previous_ids(item: ReviewableIndicio) -> tuple[str, ...]:
    raw = item.feature.properties.get("ids_anteriores")
    if not isinstance(raw, list):
        return ()
    return tuple(value for value in raw if isinstance(value, str))


def _group(reviews: Sequence[IndicioReview]) -> dict[str, list[IndicioReview]]:
    """Agrupa por tramo: una sola revisión por persona y elemento."""
    by_id: dict[str, list[IndicioReview]] = {}
    for review in reviews:
        group = by_id.setdefault(review.tramo_id, [])
        reviewer = github_user_key(review.reviewed_by)
        if any(github_user_key(r.reviewed_by) == reviewer for r in group):
            raise InvalidIndicioReviewError(
                f"{review.tramo_id}: reviewed_by repetido para el mismo tramo"
            )
        group.append(review)
    return by_id


def orphan_reason(
    tramo_id: str, indicio: str, items: Sequence[ReviewableIndicio]
) -> tuple[OrphanReason, tuple[str, ...]]:
    """Motivo cerrado de un dato (revisión, comprobación de campo) cuyo tramo ya no está
    publicado, y los `tramo_id` actuales relacionados. Nunca se traslada. Prioridad:
    `id_anterior`, `tramo_sustituido`, `indicio_retirado` (lección de #565)."""
    by_previous = tuple(i.tramo_id for i in items if tramo_id in _previous_ids(i))
    if by_previous:
        return "id_anterior", by_previous
    related = tuple(
        i.tramo_id for i in items if i.indicio == indicio or indicio in _previous_ids(i)
    )
    if related:
        return "tramo_sustituido", related
    return "indicio_retirado", ()


def _orphan(review: IndicioReview, items: Sequence[ReviewableIndicio]) -> IndicioOrphan:
    """Motivo cerrado de una revisión cuyo tramo ya no está publicado. Nunca se traslada."""
    reason, related = orphan_reason(review.tramo_id, review.indicio, items)
    return IndicioOrphan(review, reason, related)


def _latest_per_person(
    direct: Sequence[IndicioReview], inherited: Sequence[IndicioReview]
) -> tuple[IndicioReview, ...]:
    """Por persona, la decisiva más reciente entre las directas y las heredadas; en empate, la
    directa (ADR 0133 §6). Orden: el de entrada, primero las directas."""
    chosen: dict[str, IndicioReview] = {}
    for review in direct:
        chosen[github_user_key(review.reviewed_by)] = review
    for review in inherited:
        key = github_user_key(review.reviewed_by)
        current = chosen.get(key)
        if current is None or review.reviewed_at > current.reviewed_at:
            chosen[key] = review
    return tuple(chosen.values())


def _inherited(
    item: ReviewableIndicio, by_id: dict[str, list[IndicioReview]]
) -> tuple[tuple[IndicioReview, ...], bool]:
    """Rechazos de los otros orígenes de una feature unida (por su `tramo` y su `indicio` de
    origen) y si alguno de ellos tiene una aprobación con su huella de origen."""
    rejected: list[IndicioReview] = []
    conflict = False
    for origin in item.origins[1:]:
        for review in by_id.get(origin.tramo_id, ()):
            if review.indicio != origin.indicio_id:
                continue  # no es la decisión sobre ese origen: queda huérfana como hoy
            if review.status == "rejected":
                rejected.append(review)
            elif review.indicio_sha256 == origin.fingerprint:
                conflict = True
    return tuple(rejected), conflict


def _accept(review: IndicioReview, transfer: ReviewTransfer) -> bool:
    """Viaja la decisión sobre el indicio de origen: un rechazo siempre; una aprobación solo si
    su huella es la del origen (vigente)."""
    if transfer.collection != "indicios" or review.indicio != transfer.origin_indicio:
        return False
    return review.status == "rejected" or review.indicio_sha256 == transfer.origin_fingerprint


def _move(review: IndicioReview, transfer: ReviewTransfer) -> IndicioReview:
    """La revisión entera sobre el destino: solo cambian los campos que dependen del tramo."""
    assert transfer.target_indicio is not None  # garantizado en la colección indicios
    return replace(
        review,
        tramo_id=transfer.target_id,
        indicio=transfer.target_indicio,
        indicio_sha256=transfer.target_fingerprint,
    )


def transferred_indicio_reviews(
    reviews: IndicioReviewSet,
) -> dict[str, list[tuple[IndicioReview, IndicioReview]]]:
    """Por tramo de destino, las revisiones que le llegan por traslado: (copia, original)."""
    transfers = tuple(t for t in reviews.transfers if t.collection == "indicios")
    if not transfers:
        return {}
    return carry(
        transfers,
        _group(reviews.reviews),
        lambda r: r.reviewed_by,
        lambda r: r.reviewed_at,
        _accept,
        _move,
    )


def reconcile_indicios(
    municipality_code: str,
    reviewables: Sequence[ReviewableIndicio],
    reviews: IndicioReviewSet,
    fingerprints: Mapping[str, str] | None = None,
) -> IndicioReviewState:
    """Cruza los tramos publicados de un municipio con sus revisiones y resuelve el estado de
    cada uno (tabla común). Un tramo repetido, una revisión repetida, una revisión cuyo
    `indicio` no es el del tramo publicado o un desempate mal formado lanzan
    `InvalidIndicioReviewError` (mensaje por `tramo_id`, sin valores). `fingerprints` (#1081,
    ADR 0179 §5) da la huella vigente de cada tramo cuando solo se conoce el índice de paquetes
    desplegado y no la feature (sin él, la de `indicio_fingerprint`)."""
    ids = [item.tramo_id for item in reviewables]
    if len(set(ids)) != len(ids):
        raise InvalidIndicioReviewError("revisión: tramo repetido en la entrada")
    if any(item.municipality_code != municipality_code for item in reviewables):
        raise InvalidIndicioReviewError("revisión: tramo de otro municipio en la entrada")
    by_id = _group(reviews.reviews)
    published = {item.tramo_id: item for item in reviewables}
    for tramo_id, group in by_id.items():
        item = published.get(tramo_id)
        if item is not None and any(r.indicio != item.indicio for r in group):
            raise InvalidIndicioReviewError(
                f"{tramo_id}: indicio no coincide con el tramo publicado"
            )
    incoming = transferred_indicio_reviews(reviews)
    reviewed: list[ReviewedIndicio] = []
    heirs: set[int] = set()  # id() de las revisiones heredadas o trasladadas: no son huérfanas
    for item in reviewables:
        fingerprint = (
            indicio_fingerprint(item) if fingerprints is None else fingerprints[item.tramo_id]
        )
        direct = tuple(by_id.get(item.tramo_id, ()))
        candidates, conflict = _inherited(item, by_id)
        heirs.update(id(r) for r in candidates)
        arrived = incoming.get(item.tramo_id, ())
        if any(copy.indicio != item.indicio for copy, _ in arrived):
            raise InvalidIndicioReviewError(
                f"{item.tramo_id}: el indicio de un traslado no es el del tramo publicado"
            )
        heirs.update(id(root) for _, root in arrived)
        copies = tuple(copy for copy, _ in arrived)
        extra = candidates + copies
        found = _latest_per_person(direct, extra) if extra else direct
        inherited = tuple(r for r in found if any(r is c for c in candidates))
        transferred = tuple(r for r in found if any(r is c for c in copies))
        try:
            status, used, mode = resolve_reviews(found, fingerprint, reviews.roster)
        except ReviewResolutionError as error:
            raise InvalidIndicioReviewError(f"{item.tramo_id}: {error}") from error
        reviewed.append(
            ReviewedIndicio(
                item,
                _label(item),
                fingerprint,
                status,
                found,
                used,
                mode,
                inherited=inherited,
                origin_conflict=conflict,
                transferred=transferred,
            )
        )
    orphans = tuple(
        _orphan(review, reviewables)
        for review in sorted(
            (r for r in reviews.reviews if r.tramo_id not in published and id(r) not in heirs),
            key=lambda r: (r.tramo_id, github_user_key(r.reviewed_by)),
        )
    )
    return IndicioReviewState(
        municipality_code,
        tuple(reviewed),
        orphans,
        reviews.roster,
        reviews.no_transfers,
        reviews.transfers,
    )

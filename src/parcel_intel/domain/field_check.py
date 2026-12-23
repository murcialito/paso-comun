"""Comprobaciones de campo de indicios y candidatos — historia #655, ADR 0123.

Dato **aparte** de la revisión: `comprobado_en_campo` | `no_comprobable` (ausencia de registro =
«sin comprobar»). No cambia `confianza`, el estado de revisión, su huella ni
`revisiones/<alias>.json`. El elemento es (municipio, colección, id): un tramo de indicio
publicado (`tramo_id`, huella `indicio_fingerprint`) o un candidato a corte (`candidate_id`,
huella `candidate_fingerprint`).

Una comprobación **caduca** si su huella no es la actual del elemento; queda **huérfana** si el
elemento ya no está, con motivo cerrado. Ninguna se borra; solo pasa a otro elemento con un
traslado explícito de `curated/<colección>/<ine>/traslados/` (historia #847, ADR 0148).
A `curated/campo/` (git público) solo llega resultado, **mes**, huella, alias, `registrado_en`
y `registro_id`: nunca notas, fotos ni el día (esos viven en el registro privado del backoffice).

Los mensajes de error empiezan por el id ya validado y nunca repiten el valor rechazado.
Solo stdlib y `domain`.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Final, Literal, get_args

from parcel_intel.domain.candidate_review import candidate_fingerprint, is_candidate_id, is_sha256
from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.field_check_texts import (
    PublicFieldMark as PublicFieldMark,
)
from parcel_intel.domain.field_check_texts import (
    UnapprovedFieldCheckTextError,
    field_check_mark_text,
    field_check_texts_approved,
)
from parcel_intel.domain.human_review import github_user_key, is_github_user
from parcel_intel.domain.indicio_package import ReviewableIndicio, indicio_fingerprint
from parcel_intel.domain.indicio_review import is_tramo_id, orphan_reason
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.review_transfer import NoTransfer, ReviewTransfer, carry

FieldCollection = Literal["indicios", "candidatos"]
FieldResult = Literal["comprobado_en_campo", "no_comprobable"]
FieldOrphanReason = Literal[
    "tramo_sustituido",
    "id_anterior",
    "indicio_retirado",
    "candidato_retirado",
    "sin_fichero_de_candidatos",
]

FIELD_COLLECTIONS: Final[tuple[str, ...]] = get_args(FieldCollection)
FIELD_RESULTS: Final[tuple[str, ...]] = get_args(FieldResult)
FIELD_ORPHAN_REASONS: Final[tuple[str, ...]] = get_args(FieldOrphanReason)

MONTH_RE: Final = re.compile(r"^20[0-9]{2}-(0[1-9]|1[0-2])$")
RECORD_ID_RE: Final = re.compile(r"^[0-9a-f]{16}$")

MAX_FIELD_NOTE: Final = 1000
"""Tope de la nota de campo (solo existe en el registro privado; lo usa el Worker)."""
MAX_FIELD_PHOTOS: Final = 10

FIELD_NOTE_MARKERS: Final[tuple[str, ...]] = (
    "don",
    "doña",
    "sr.",
    "sra.",
    "señor",
    "señora",
    "herederos",
    "hermanos",
    "s.l.",
    "s.a.",
    "sociedad",
    "polígono",
)
"""Marcas de persona o sociedad que el Worker rechaza en una nota (en minúscula, por palabra
completa). No incluye «finca» ni «parcela», que son vocabulario normal de campo. Se comparan
con las del Worker en la hija de importación (#658)."""

PHOTO_NAME_RE: Final = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}\.(jpe?g|png|heic)$", re.IGNORECASE
)
"""Nombre de fichero de foto (sin rutas). Solo existe en el registro privado."""


class InvalidFieldCheckError(ValueError):
    """Una comprobación no cumple sus invariantes. El mensaje empieza por el id (ya validado)
    o por «comprobación» si no lo es, y nunca repite el valor rechazado."""


def is_field_id(collection: str, value: object) -> bool:
    if collection == "indicios":
        return is_tramo_id(value)
    return is_candidate_id(value)


@dataclass(frozen=True)
class FieldCheck:
    """Una comprobación tal como la importó el fundador a `curated/campo/<ine>/<alias>.json`."""

    collection: FieldCollection
    element_id: str
    result: FieldResult
    month: str  # `AAAA-MM`
    fingerprint: str  # 64 hex: la huella del elemento cuando se comprobó
    checked_by: str  # alias = nombre del fichero
    registered_at: datetime  # con zona
    record_id: str  # 16 hex
    indicio: str | None = None  # id público del indicio; solo (y siempre) en `indicios`

    def __post_init__(self) -> None:
        if self.collection not in FIELD_COLLECTIONS:
            raise InvalidFieldCheckError("comprobación: colección desconocida")
        if not is_field_id(self.collection, self.element_id):
            raise InvalidFieldCheckError("comprobación: id no cumple el formato de su colección")
        if self.result not in FIELD_RESULTS:
            self._fail("resultado de campo desconocido")
        if not isinstance(self.month, str) or MONTH_RE.fullmatch(self.month) is None:
            self._fail("mes debe tener la forma AAAA-MM")
        if not is_sha256(self.fingerprint):
            self._fail("huella_sha256 debe ser 64 hex minúsculas")
        if not is_github_user(self.checked_by):
            self._fail("registrado_por debe ser un usuario de GitHub")
        if not isinstance(self.registered_at, datetime) or self.registered_at.tzinfo is None:
            self._fail("registrado_en necesita zona horaria")
        if not isinstance(self.record_id, str) or RECORD_ID_RE.fullmatch(self.record_id) is None:
            self._fail("registro_id debe ser 16 hex minúsculas")
        if self.collection == "indicios":
            if not is_tramo_id(self.indicio):
                self._fail("indicio no cumple el formato de id")
        elif self.indicio is not None:
            self._fail("indicio solo se admite en la colección indicios")

    def _fail(self, reason: str) -> None:
        raise InvalidFieldCheckError(f"{self.element_id}: {reason}")

    @property
    def key(self) -> tuple[str, str]:
        return (self.collection, self.element_id)


@dataclass(frozen=True)
class FieldCheckSet:
    """Lo que devuelve el port: las comprobaciones de un municipio, de todas las revisoras."""

    checks: tuple[FieldCheck, ...] = ()
    # Traslados de las dos colecciones, en orden de fichero (#847, ADR 0148); al final, con
    # defecto (lección de #463).
    transfers: tuple[ReviewTransfer, ...] = ()
    # `sin_traslado` de esas dos colecciones (#935): orígenes que el traslado listó con motivo.
    no_transfers: tuple[NoTransfer, ...] = ()


@dataclass(frozen=True)
class CheckedElement:
    """Un elemento actual con comprobaciones, tal como están hoy."""

    collection: FieldCollection
    element_id: str
    fingerprint: str  # la huella actual del elemento
    checks: tuple[FieldCheck, ...]  # todas, por alias

    def current(self) -> tuple[FieldCheck, ...]:
        """Las de huella igual a la actual."""
        return tuple(c for c in self.checks if c.fingerprint == self.fingerprint)

    def stale(self) -> tuple[FieldCheck, ...]:
        """Las de huella distinta de la actual (caducadas)."""
        return tuple(c for c in self.checks if c.fingerprint != self.fingerprint)


@dataclass(frozen=True)
class FieldOrphan:
    check: FieldCheck
    reason: FieldOrphanReason
    related: tuple[str, ...] = ()  # `tramo_id` actuales relacionados (en el orden publicado)


@dataclass(frozen=True)
class FieldCheckState:
    municipality_code: str
    elements: tuple[CheckedElement, ...]  # indicios en el orden publicado; luego candidatos
    orphans: tuple[FieldOrphan, ...]
    no_transfers: tuple[NoTransfer, ...] = ()  # sin_traslado de los traslados del municipio

    def stale_count(self) -> int:
        return sum(len(e.stale()) for e in self.elements)

    def listed_orphans(self) -> tuple[tuple[FieldOrphan, str], ...]:
        """Huérfanas cuyo (colección, id) figura en un `sin_traslado` (ADR 0148 §4, enmienda de
        2026-12-23, ampliada en #935), con su motivo cerrado."""
        reasons = {(n.collection, n.origin_id): n.reason for n in self.no_transfers}
        return tuple((o, reasons[o.check.key]) for o in self.orphans if o.check.key in reasons)

    def blocking_orphans(self) -> tuple[FieldOrphan, ...]:
        """Huérfanas que ningún `sin_traslado` explica."""
        listed = {(n.collection, n.origin_id) for n in self.no_transfers}
        return tuple(o for o in self.orphans if o.check.key not in listed)

    def is_current(self) -> bool:
        """Sin comprobaciones caducadas ni huérfanas sin explicar."""
        return self.stale_count() == 0 and not self.blocking_orphans()


def _by_alias(checks: Sequence[FieldCheck]) -> tuple[FieldCheck, ...]:
    return tuple(sorted(checks, key=lambda c: github_user_key(c.checked_by)))


def _accept(check: FieldCheck, transfer: ReviewTransfer) -> bool:
    """Viaja una comprobación vigente sobre el origen (su huella es la del origen)."""
    return (
        check.collection == transfer.collection
        and check.indicio == transfer.origin_indicio
        and check.fingerprint == transfer.origin_fingerprint
    )


def _move(check: FieldCheck, transfer: ReviewTransfer) -> FieldCheck:
    """La comprobación entera (resultado y mes) sobre el destino: cambian id, indicio y huella."""
    return replace(
        check,
        element_id=transfer.target_id,
        indicio=transfer.target_indicio,
        fingerprint=transfer.target_fingerprint,
    )


def transferred_field_checks(
    checks: FieldCheckSet,
) -> dict[tuple[str, str], list[tuple[FieldCheck, FieldCheck]]]:
    """Por (colección, id de destino), las comprobaciones que le llegan por traslado."""
    found: dict[tuple[str, str], list[tuple[FieldCheck, FieldCheck]]] = {}
    for collection in FIELD_COLLECTIONS:
        transfers = tuple(t for t in checks.transfers if t.collection == collection)
        if not transfers:
            continue
        direct: dict[str, list[FieldCheck]] = {}
        for check in checks.checks:
            if check.collection == collection:
                direct.setdefault(check.element_id, []).append(check)
        carried = carry(
            transfers, direct, lambda c: c.checked_by, lambda c: c.registered_at, _accept, _move
        )
        for target, pairs in carried.items():
            found[(collection, target)] = pairs
    return found


def _with_transferred(
    direct: Sequence[FieldCheck], copies: Sequence[FieldCheck]
) -> list[FieldCheck]:
    """Por alias, la directa o la trasladada más reciente (en empate, la directa)."""
    chosen: dict[str, FieldCheck] = {github_user_key(c.checked_by): c for c in direct}
    for check in copies:
        key = github_user_key(check.checked_by)
        current = chosen.get(key)
        if (
            current is None
            or check.registered_at > current.registered_at
            # Traslado con el mismo id (ADR 0148 §4): la copia es la directa con la huella nueva.
            or replace(current, fingerprint=check.fingerprint) == check
        ):
            chosen[key] = check
    return list(chosen.values())


def reconcile_field_checks(
    municipality_code: str,
    indicios: Sequence[ReviewableIndicio],
    candidates: Sequence[CutCandidate] | None,
    checks: FieldCheckSet,
) -> FieldCheckState:
    """Cruza los elementos actuales de un municipio con sus comprobaciones. `candidates` es
    `None` si el municipio no tiene fichero de candidatos. Un elemento repetido, de otro
    municipio, una comprobación repetida de la misma revisora o una cuyo `indicio` no es el del
    tramo publicado lanzan `InvalidFieldCheckError` (mensaje por id, sin valores)."""
    ids = [item.tramo_id for item in indicios]
    if len(set(ids)) != len(ids):
        raise InvalidFieldCheckError("comprobación: tramo repetido en la entrada")
    if any(item.municipality_code != municipality_code for item in indicios):
        raise InvalidFieldCheckError("comprobación: tramo de otro municipio en la entrada")
    current_candidates = tuple(candidates) if candidates is not None else ()
    candidate_ids = {c.candidate_id for c in current_candidates}
    if len(candidate_ids) != len(current_candidates):
        raise InvalidFieldCheckError("comprobación: candidato repetido en la entrada")
    if any(c.municipality_code != municipality_code for c in current_candidates):
        raise InvalidFieldCheckError("comprobación: candidato de otro municipio en la entrada")

    grouped: dict[tuple[str, str], list[FieldCheck]] = {}
    for check in checks.checks:
        group = grouped.setdefault(check.key, [])
        alias = github_user_key(check.checked_by)
        if any(github_user_key(c.checked_by) == alias for c in group):
            raise InvalidFieldCheckError(f"{check.element_id}: registrado_por repetido")
        group.append(check)

    published = {item.tramo_id: item for item in indicios}
    for (collection, element_id), group in grouped.items():
        item = published.get(element_id) if collection == "indicios" else None
        if item is not None and any(c.indicio != item.indicio for c in group):
            raise InvalidFieldCheckError(
                f"{element_id}: indicio no coincide con el tramo publicado"
            )

    incoming = transferred_field_checks(checks)
    carried: set[int] = set()
    for key, pairs in incoming.items():
        present = key[1] in published if key[0] == "indicios" else key[1] in candidate_ids
        if not present:
            continue
        if key[0] == "indicios" and any(
            copy.indicio != published[key[1]].indicio for copy, _ in pairs
        ):
            raise InvalidFieldCheckError(
                f"{key[1]}: el indicio de un traslado no es el del tramo publicado"
            )
        carried.update(id(root) for _, root in pairs)
        grouped[key] = _with_transferred(grouped.get(key, []), [copy for copy, _ in pairs])

    elements: list[CheckedElement] = []
    for item in indicios:
        found = grouped.get(("indicios", item.tramo_id))
        if found:
            fingerprint = indicio_fingerprint(item)
            elements.append(
                CheckedElement("indicios", item.tramo_id, fingerprint, _by_alias(found))
            )
    for candidate in sorted(current_candidates, key=lambda c: c.candidate_id):
        found = grouped.get(("candidatos", candidate.candidate_id))
        if found:
            fingerprint = candidate_fingerprint(candidate)
            elements.append(
                CheckedElement("candidatos", candidate.candidate_id, fingerprint, _by_alias(found))
            )

    orphans: list[FieldOrphan] = []
    for check in sorted(
        checks.checks,
        key=lambda c: (c.collection != "indicios", c.element_id, github_user_key(c.checked_by)),
    ):
        if id(check) in carried:
            continue
        if check.collection == "indicios":
            if check.element_id in published:
                continue
            assert check.indicio is not None  # garantizado por FieldCheck
            reason, related = orphan_reason(check.element_id, check.indicio, indicios)
            orphans.append(FieldOrphan(check, reason, related))
        elif check.element_id not in candidate_ids:
            orphans.append(
                FieldOrphan(
                    check,
                    "sin_fichero_de_candidatos" if candidates is None else "candidato_retirado",
                )
            )
    return FieldCheckState(municipality_code, tuple(elements), tuple(orphans), checks.no_transfers)


def public_field_mark(
    element: CheckedElement, validation: TextValidation | None = None
) -> PublicFieldMark | None:
    """Marca pública de un elemento: el **último mes** de sus comprobaciones vigentes
    `comprobado_en_campo`. `no_comprobable`, caducadas y huérfanas no dan marca. Sin nada que
    dar devuelve `None` sin mirar la marca de validación; con una marca que dar y sin la
    marca vigente, lanza `UnapprovedFieldCheckTextError`."""
    months = [c.month for c in element.current() if c.result == "comprobado_en_campo"]
    if not months:
        return None
    if not field_check_texts_approved(validation):
        raise UnapprovedFieldCheckTextError()
    month = max(months)
    return PublicFieldMark("comprobado_en_campo", month, field_check_mark_text(month))

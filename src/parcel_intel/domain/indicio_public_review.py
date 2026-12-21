"""Marca pública de la revisión y del campo de cada tramo de indicio — historia #735, ADR 0129.

Cruza el estado de revisión (`reconcile_indicios`, ADR 0107) y el de campo
(`reconcile_field_checks`, ADR 0123) con los tramos publicados y decide qué marca lleva cada
uno. Solo dan marca las decisiones **vigentes**: una aprobación caducada, una revisión o
comprobación huérfana, un voto con doble revisión obligatoria o una disputa dejan el tramo
sin marca. Un rechazo retira el tramo de lo publicado (ADR 0153, #871) solo si todas las
decisiones que lo fijan llevan la huella actual: retirar afirma algo sobre lo que se ve hoy.

Ni motivo, ni nota, ni revisora, ni modalidad, ni fechas salen de aquí. No toca `confianza` ni
`convergencia`. Aplicar las marcas a la publicación (`with_review_marks`) vive en
`published_discrepancy` para no crear un ciclo de imports. Solo stdlib y `domain`.
"""

from parcel_intel.domain import indicio_informative_texts as informative_texts
from parcel_intel.domain import indicio_public_review_texts as texts
from parcel_intel.domain.field_check import FieldCheckState, public_field_mark
from parcel_intel.domain.field_check_texts import PublicFieldMark
from parcel_intel.domain.indicio_public_marks import (
    IndicioPublicMarking,
    IndicioPublicMarks,
    IndicioReviewNotes,
    PublicInformativeMark,
    PublicReviewMark,
    ReviewOutcome,
)
from parcel_intel.domain.indicio_review import IndicioReviewState, ReviewedIndicio
from parcel_intel.domain.public_card import TextValidation


def public_review_mark(reviewed: ReviewedIndicio) -> ReviewOutcome | None:
    """`approved` → «revisado». `rejected` → «retirado» solo si no hay conflicto entre
    orígenes y TODAS las decisiones de `used` tienen `indicio_sha256` igual a
    `reviewed.fingerprint` o, si su `tramo` es un origen de una feature unida, a la huella de ese
    origen (ADR 0129 §3 enmendado por los ADR 0133 §8 y 0153 §1). Cualquier otro estado, None."""
    if reviewed.status == "approved":
        return "revisado"
    if reviewed.status == "rejected" and reviewed.used and not reviewed.origin_conflict:
        origins = {o.tramo_id: o.fingerprint for o in reviewed.item.origins}
        if all(
            r.indicio_sha256 == reviewed.fingerprint
            or (r.tramo_id in origins and r.indicio_sha256 == origins[r.tramo_id])
            for r in reviewed.used
        ):
            return "retirado"
    return None


def retired_by_review(review_state: IndicioReviewState) -> frozenset[str]:
    """Los `tramo_id` con rechazo vigente: no se publican (ADR 0153 §1). Lo usan la publicación
    y la guarda de la republicación (§4)."""
    return frozenset(
        item.tramo_id for item in review_state.indicios if public_review_mark(item) == "retirado"
    )


def indicio_public_marks(
    review_state: IndicioReviewState,
    field_state: FieldCheckState,
    validation: TextValidation | None = None,
    informative_validation: TextValidation | None = None,
) -> IndicioPublicMarking:
    """Una entrada por tramo que sigue con alguna marca, en el orden de la colección, los
    `tramo_id` que se retiran por un rechazo vigente (#871, ADR 0153) y las notas (None si el
    municipio no tiene revisiones ni comprobaciones). Un retirado no lleva ni marca de campo ni
    informativo. Lanza `UnapprovedIndicioPublicReviewTextError` si hay una marca «revisado» que
    dar y la marca de los textos no es la vigente, y `UnapprovedFieldCheckTextError` (de
    `public_field_mark`) con la de campo.

    Un tramo «revisado» con calificativos informativos vigentes gana `informative` con sus
    textos aprobados (#825, ADR 0145); si la marca de esos textos no es la vigente, lanza
    `UnapprovedIndicioInformativeTextError`. `estrechamiento_requiere_deslinde` no da marca."""
    field_by_id = {e.element_id: e for e in field_state.elements if e.collection == "indicios"}
    marks: list[IndicioPublicMarks] = []
    retired: list[str] = []
    reviewed = field_marks = informative = 0
    for item in review_state.indicios:
        state = public_review_mark(item)
        if state == "retirado":
            retired.append(item.tramo_id)
            continue
        review = PublicReviewMark("revisado", texts.REVIEWED_MARK_TEXT) if state else None
        if review is not None and not texts.indicio_public_review_texts_approved(validation):
            raise texts.UnapprovedIndicioPublicReviewTextError()
        field: PublicFieldMark | None = None
        element = field_by_id.get(item.tramo_id)
        if element is not None:
            field = public_field_mark(element)
        informative_mark: PublicInformativeMark | None = None
        if state == "revisado":
            card_texts = informative_texts.informative_card_texts(item.qualifiers)
            if card_texts:
                if not informative_texts.indicio_informative_texts_approved(informative_validation):
                    raise informative_texts.UnapprovedIndicioInformativeTextError()
                informative_mark = PublicInformativeMark(card_texts)
                informative += 1
        if review is None and field is None:
            continue
        if state == "revisado":
            reviewed += 1
        if field is not None:
            field_marks += 1
        marks.append(IndicioPublicMarks(item.tramo_id, review, field, informative_mark))
    has_reviews = any(i.reviews for i in review_state.indicios) or bool(review_state.orphans)
    has_checks = bool(field_state.elements) or bool(field_state.orphans)
    if not has_reviews and not has_checks:
        return IndicioPublicMarking(tuple(marks), tuple(retired), None)
    used_validation = (
        (texts.INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION if validation is None else validation)
        if reviewed
        else None
    )
    notes = IndicioReviewNotes(
        reviewed=reviewed,
        withdrawn=len(retired),
        unmarked=len(review_state.indicios) - reviewed - len(retired),
        field_marks=field_marks,
        validation=used_validation,
        stale_reviews=len(review_state.stale_ids()),
        orphan_reviews=len(review_state.orphans),
        stale_checks=field_state.stale_count(),
        orphan_checks=len(field_state.orphans),
        informative=informative,
        informative_validation=(
            (
                informative_texts.INDICIO_INFORMATIVE_TEXT_VALIDATION
                if informative_validation is None
                else informative_validation
            )
            if informative
            else None
        ),
    )
    return IndicioPublicMarking(tuple(marks), tuple(retired), notes)

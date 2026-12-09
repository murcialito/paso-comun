"""Textos públicos de la marca de revisión de los indicios — historia #735, ADR 0129.

Dos marcas cortas y neutras («Revisado a mano.» y «Revisado a mano: sin confirmar.») y el aviso
de imágenes de un tramo revisado (el de siempre dice «no ha sido revisado por una persona» y
se contradiría con la marca). Los valores son **propuestas**: los decide el fundador en la PR
(lección de #567). `INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION` se queda en `None` hasta que él dé
la marca; sin ella vigente, un municipio con una marca de revisión que dar no se publica.

`FIELD_MARK_ON_UNCONFIRMED` entra en la huella: junto a «sin confirmar», «comprobado sobre el
terreno» se leería como el motivo del rechazo; lo fija el fundador al dar la marca. No hay
texto público para `no_comprobable`.

Solo stdlib y `domain`; puro y determinista.
"""

import hashlib
from typing import Final

from parcel_intel.domain.public_card import TextValidation

REVIEWED_MARK_TEXT: Final = "Revisado a mano."
UNCONFIRMED_MARK_TEXT: Final = "Revisado a mano: sin confirmar."
INDICIO_IMAGES_WARNING_REVIEWED: Final = (
    "Imágenes limitadas: solo se muestran dos épocas de este tramo. "
    "Las imágenes muestran el terreno; no prueban nada."
)
FIELD_MARK_ON_UNCONFIRMED: Final = False
"""¿Sale la marca de campo en un tramo «sin confirmar»? Recomendación: no."""

INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION: TextValidation | None = None
"""Marca del visto bueno del fundador: fecha, URL y sha256 de
`indicio_public_review_text_fingerprint()`. La da él, no un agente."""

INDICIO_PUBLIC_REVIEW_TEXTS_NOT_APPROVED: Final = (
    "los textos de la marca de revisión de los indicios no tienen el visto bueno del fundador"
)


class UnapprovedIndicioPublicReviewTextError(Exception):
    """Hay una marca de revisión que dar y el texto no tiene la marca de validación vigente."""

    def __init__(self) -> None:
        super().__init__(INDICIO_PUBLIC_REVIEW_TEXTS_NOT_APPROVED)


def indicio_public_review_text_fingerprint() -> str:
    """Texto canónico de lo que aprueba el fundador."""
    return "\n".join(
        (
            f"REVISADO|{REVIEWED_MARK_TEXT}",
            f"SIN_CONFIRMAR|{UNCONFIRMED_MARK_TEXT}",
            f"AVISO_IMAGENES|{INDICIO_IMAGES_WARNING_REVIEWED}",
            f"CAMPO_EN_SIN_CONFIRMAR|{'true' if FIELD_MARK_ON_UNCONFIRMED else 'false'}",
        )
    )


def compute_indicio_public_review_text_hash() -> str:
    return hashlib.sha256(indicio_public_review_text_fingerprint().encode("utf-8")).hexdigest()


def indicio_public_review_texts_approved(validation: TextValidation | None = None) -> bool:
    """La marca existe y su huella es la de los textos de hoy (sin argumento, la marca vigente
    del módulo, leída en cada llamada)."""
    mark = INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION if validation is None else validation
    return mark is not None and mark.text_hash == compute_indicio_public_review_text_hash()

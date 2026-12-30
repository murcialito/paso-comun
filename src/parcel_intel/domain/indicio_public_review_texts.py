"""Textos públicos de la marca de revisión de los indicios — historia #735, ADR 0129.

Una marca corta y neutra («Revisado a mano.») y el aviso de imágenes de un tramo revisado (el de
siempre dice «no ha sido revisado por una persona» y se contradiría con la marca). Los valores
son **propuestas**: los decide el fundador en la PR (lección de #567). El fundador dio la
marca el 2026-12-09 (comentario de #735); si cambia un texto, la marca deja de valer y un
municipio con una marca de revisión que dar no se publica.

Desde el ADR 0153 (#871) un tramo con rechazo vigente no se publica: ya no hay marca «sin
confirmar» ni marca de campo sobre ella. Sus dos líneas siguen en la huella, tal cual y como
histórico (`_LEGACY_FINGERPRINT_LINES`), para que la marca del fundador del 2026-12-09 siga
valiendo sin pedirle otra para textos que no cambian. No hay texto público para
`no_comprobable`.

Solo stdlib y `domain`; puro y determinista.
"""

import hashlib
from datetime import date
from typing import Final

from parcel_intel.domain.public_card import TextValidation

REVIEWED_MARK_TEXT: Final = "Revisado por una persona."
INDICIO_IMAGES_WARNING_REVIEWED: Final = (
    "Las imágenes muestran el terreno en cada vuelo disponible; no prueban por sí solas que no "
    "se pueda pasar."
)
_LEGACY_FINGERPRINT_LINES: Final = (
    "SIN_CONFIRMAR|Revisado a mano: sin confirmar.",
    "CAMPO_EN_SIN_CONFIRMAR|false",
)
"""Histórico (ADR 0153 §3): las dos líneas de la marca «sin confirmar» y de su campo, que ya no
se publican, byte a byte como las aprobó el fundador el 2026-12-09. Solo entran en la huella."""

INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 30),
    validation_url="https://github.com/murcialito/paso-comun/issues/1125#issuecomment-8224352598",
    text_hash="8dd91fc8f89cfeb71d3e2e03689031e29ca2451394f022c2bfc26984fb392e9d",
)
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
    """Texto canónico de lo que aprueba el fundador. Conserva las líneas históricas en su
    sitio (ADR 0153 §3): la huella no cambia ni un byte."""
    sin_confirmar, campo_en_sin_confirmar = _LEGACY_FINGERPRINT_LINES
    return "\n".join(
        (
            f"REVISADO|{REVIEWED_MARK_TEXT}",
            sin_confirmar,
            f"AVISO_IMAGENES|{INDICIO_IMAGES_WARNING_REVIEWED}",
            campo_en_sin_confirmar,
        )
    )


def compute_indicio_public_review_text_hash() -> str:
    return hashlib.sha256(indicio_public_review_text_fingerprint().encode("utf-8")).hexdigest()


def indicio_public_review_texts_approved(validation: TextValidation | None = None) -> bool:
    """La marca existe y su huella es la de los textos de hoy (sin argumento, la marca vigente
    del módulo, leída en cada llamada)."""
    mark = INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION if validation is None else validation
    return mark is not None and mark.text_hash == compute_indicio_public_review_text_hash()

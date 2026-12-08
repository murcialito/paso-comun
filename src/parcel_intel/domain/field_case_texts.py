"""Frase que acompaña a los casos de campo **positivos** en la salida de `casos-campo` —
historia #547, ADR 0125 (§10).

Solo va en la consola, nunca en el fichero `casos_campo@1` (que solo lleva valores cerrados), y
solo junto a un positivo. No dice que el camino sea público ni nada sobre la finca. El texto lo
aprueba el fundador (lección de #567): sin `FIELD_CASE_TEXT_VALIDATION` vigente no se imprime y la
línea lleva solo el valor cerrado.

Solo stdlib y `domain`; puro y determinista.
"""

import hashlib
from datetime import date
from typing import Final

from parcel_intel.domain.public_card import TextValidation

FIELD_CASE_POSITIVE_TEXT: Final = (
    "Revisado a mano y comprobado sobre el terreno. No dice que el camino sea público."
)

FIELD_CASE_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 8),
    validation_url="https://github.com/murcialito/paso-comun/issues/547#issuecomment-7514110524",
    text_hash="a9dfdaf8c280a3f8e8c0d9f6d5b272fa4fd335700a51714bf67de5b2190b06b1",
)
"""Marca del visto bueno del fundador: fecha, URL y sha256 de `field_case_text_fingerprint()`.
Si cambia la frase, la huella deja de coincidir y la frase deja de imprimirse hasta una marca
nueva del fundador."""


def field_case_text_fingerprint() -> str:
    """Texto canónico de lo que aprueba el fundador: la frase de los positivos."""
    return f"POSITIVO|{FIELD_CASE_POSITIVE_TEXT}"


def compute_field_case_text_hash() -> str:
    return hashlib.sha256(field_case_text_fingerprint().encode("utf-8")).hexdigest()


def field_case_texts_approved(validation: TextValidation | None = None) -> bool:
    """La marca existe y su huella es la de la frase de hoy (sin argumento, la marca vigente del
    módulo, leída en cada llamada)."""
    mark = FIELD_CASE_TEXT_VALIDATION if validation is None else validation
    return mark is not None and mark.text_hash == compute_field_case_text_hash()

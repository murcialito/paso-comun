"""Texto público de la marca de comprobación de campo — historia #655, ADR 0123 (§8).

La marca es una sola frase con el mes y el año: «Comprobado sobre el terreno, <mes> de
<año>». No dice que el camino sea público ni nada sobre la finca, y no sustituye a la
`confianza`. El texto lo aprueba el fundador (lección de #567): `FIELD_CHECK_TEXT_VALIDATION`
se queda en `None` hasta que él dé la marca; sin ella vigente no sale ninguna marca.

Solo stdlib y `domain`; puro y determinista.
"""

import hashlib
from dataclasses import dataclass
from datetime import date
from typing import Final, Literal

from parcel_intel.domain.public_card import TextValidation


@dataclass(frozen=True)
class PublicFieldMark:
    """Lo único que se publica de una comprobación: el valor cerrado, el mes y la frase."""

    valor: Literal["comprobado_en_campo"]
    mes: str  # `AAAA-MM`
    texto: str


FIELD_CHECK_MARK_TEMPLATE: Final = "Comprobado sobre el terreno, {mes} de {anio}"

MONTH_NAMES: Final[tuple[str, ...]] = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)
"""Los doce meses, en minúscula y en orden (índice = mes - 1)."""

FIELD_CHECK_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 7),
    validation_url="https://github.com/murcialito/paso-comun/issues/655#issuecomment-7486053359",
    text_hash="bc7c0f636f2f676069715da41bb2e6710799bb2ca4ffaa2e972b2132516e0214",
)
"""Marca del visto bueno del fundador: fecha, URL y sha256 de `field_check_text_fingerprint()`.
La da él, no un agente: mientras sea `None`, `public_field_mark` lanza
`UnapprovedFieldCheckTextError` si hay una marca que dar."""

FIELD_CHECK_TEXTS_NOT_APPROVED: Final = (
    "los textos de la marca de comprobación de campo no tienen el visto bueno del fundador"
)


class UnapprovedFieldCheckTextError(Exception):
    """Hay una marca que dar y el texto no tiene la marca de validación vigente."""

    def __init__(self) -> None:
        super().__init__(FIELD_CHECK_TEXTS_NOT_APPROVED)


def field_check_text_fingerprint() -> str:
    """Texto canónico de lo que aprueba el fundador: la plantilla y los doce meses."""
    return "\n".join(
        (
            f"PLANTILLA|{FIELD_CHECK_MARK_TEMPLATE}",
            f"MESES|{','.join(MONTH_NAMES)}",
        )
    )


def compute_field_check_text_hash() -> str:
    return hashlib.sha256(field_check_text_fingerprint().encode("utf-8")).hexdigest()


def field_check_texts_approved(validation: TextValidation | None = None) -> bool:
    """La marca existe y su huella es la de los textos de hoy (sin argumento, la marca vigente
    del módulo, leída en cada llamada)."""
    mark = FIELD_CHECK_TEXT_VALIDATION if validation is None else validation
    return mark is not None and mark.text_hash == compute_field_check_text_hash()


def field_check_mark_text(month: str) -> str:
    """«Comprobado sobre el terreno, diciembre de 2026» para `month` = `2026-12`."""
    year, number = month.split("-")
    return FIELD_CHECK_MARK_TEMPLATE.format(mes=MONTH_NAMES[int(number) - 1], anio=year)

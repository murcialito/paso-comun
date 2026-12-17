"""Textos públicos de la capa informativa de indicios — historia #825, ADR 0145.

Título y nota de la capa «Trazados informativos (prioridad baja)» y un texto de ficha por cada
calificativo informativo de #820 (`INFORMATIVE_QUALIFIERS`). Son literales **aprobados** por el
fundador el 16-12-2026 en #820: el título, la nota y los dos primeros textos en
https://github.com/murcialito/paso-comun/issues/820#issuecomment-7784245386 (aprobados en
https://github.com/murcialito/paso-comun/issues/820#issuecomment-7784295098) y el tercero en
https://github.com/murcialito/paso-comun/issues/820#issuecomment-7784473442. No se reescriben:
si un texto cambia, la marca deja de valer y un municipio con un tramo informativo que publicar
no se publica (patrón del ADR 0129 §6).

Módulo aparte de `indicio_public_review_texts` para no invalidar la marca vigente de #735. El
identificador del calificativo no sale de aquí: solo sus textos. Solo stdlib y `domain`.
"""

import hashlib
from collections.abc import Mapping
from datetime import date
from types import MappingProxyType
from typing import Final

from parcel_intel.domain.indicio_review import (
    INDICIO_QUALIFIERS,
    INFORMATIVE_QUALIFIERS,
    IndicioQualifier,
)
from parcel_intel.domain.public_card import TextValidation

INFORMATIVE_LAYER_TITLE: Final = "Trazados informativos (prioridad baja)"
INFORMATIVE_LAYER_NOTE: Final = (
    "Tramos revisados por una persona que difieren del trazado oficial pero no impiden el "
    "paso. Son informativos: no son cortes ni indican ninguna irregularidad. Pueden interesar "
    "al ayuntamiento para aclarar el trazado."
)
INFORMATIVE_CARD_TEXTS: Final[Mapping[IndicioQualifier, str]] = MappingProxyType(
    {
        "desplazado_transitable": (
            "Informativo: trazado desplazado respecto al oficial, transitable."
        ),
        "acceso_dificil_sin_ocupacion": (
            "Informativo: acceso difícil por una obra o un desnivel; no se observa ocupación."
        ),
        "desdibujado_sin_ocupacion": (
            "Informativo: el camino se ha ido desdibujando con el tiempo; no se observa ocupación."
        ),
    }
)
"""Un texto por calificativo informativo; claves == `INFORMATIVE_QUALIFIERS`."""

INDICIO_INFORMATIVE_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 16),
    validation_url="https://github.com/murcialito/paso-comun/issues/820#issuecomment-7784295098",
    text_hash="e1ff13412f40e2a8cdd15fe8158d891c9048a689913c7fcf46641a0d58f34368",
)
"""Marca del visto bueno del fundador: fecha, URL de la aprobación y sha256 de
`indicio_informative_text_fingerprint()` con los literales aprobados tal cual."""

INDICIO_INFORMATIVE_TEXTS_NOT_APPROVED: Final = (
    "los textos de la capa informativa de indicios no tienen el visto bueno del fundador"
)


class UnapprovedIndicioInformativeTextError(Exception):
    """Hay un tramo informativo que publicar y los textos no tienen la marca vigente."""

    def __init__(self) -> None:
        super().__init__(INDICIO_INFORMATIVE_TEXTS_NOT_APPROVED)


def informative_card_texts(qualifiers: tuple[IndicioQualifier, ...]) -> tuple[str, ...]:
    """Textos de ficha de los calificativos informativos de `qualifiers`, en el orden de
    `INDICIO_QUALIFIERS`; los no informativos se ignoran."""
    present = set(qualifiers)
    return tuple(
        INFORMATIVE_CARD_TEXTS[q]
        for q in INDICIO_QUALIFIERS
        if q in present and q in INFORMATIVE_QUALIFIERS
    )


def indicio_informative_text_fingerprint() -> str:
    """Texto canónico de lo que aprueba el fundador."""
    return "\n".join(
        (
            f"CAPA_TITULO|{INFORMATIVE_LAYER_TITLE}",
            f"CAPA_NOTA|{INFORMATIVE_LAYER_NOTE}",
            *(
                f"{q}|{INFORMATIVE_CARD_TEXTS[q]}"
                for q in INDICIO_QUALIFIERS
                if q in INFORMATIVE_QUALIFIERS
            ),
        )
    )


def compute_indicio_informative_text_hash() -> str:
    return hashlib.sha256(indicio_informative_text_fingerprint().encode("utf-8")).hexdigest()


def indicio_informative_texts_approved(validation: TextValidation | None = None) -> bool:
    """La marca existe y su huella es la de los textos de hoy (sin argumento, la marca vigente
    del módulo, leída en cada llamada)."""
    mark = INDICIO_INFORMATIVE_TEXT_VALIDATION if validation is None else validation
    return mark is not None and mark.text_hash == compute_indicio_informative_text_hash()

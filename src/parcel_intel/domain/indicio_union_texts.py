"""Textos de la ficha de un tramo unido por fuente de contraste (historia #759, ADR 0133 §4) y
reglas técnicas del `.procedencia.json` (#759 y #804, ADR 0140).

Patrón `TextValidation` (como `published_stretches.STRETCH_TEXTS`): los textos públicos nuevos
llevan la marca del fundador con la huella de `union_text_fingerprint()`. Sin la marca vigente
no se une ningún `AUSENTE_EN_FUENTE` (CA10); los `SOLAPE` usan el texto de hoy y se unen igual.

Módulo hoja: solo importa `public_card`. Solo stdlib.
"""

import hashlib
from collections.abc import Mapping, Sequence
from datetime import date
from types import MappingProxyType
from typing import Final

from parcel_intel.domain.public_card import TextValidation

UNION_CARD_TEMPLATE: Final = (
    "Indicio a verificar: según {fuente_a} ({anio_a}), existe un trazado en este "
    "tramo que no aparece ni en {fuentes_b}."
)
UNION_SOURCE_ITEM: Final = "{fuente} ({anio})"
UNION_SOURCE_JOINER: Final = " ni en "

UNION_TEXTS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "UNION_CARD_TEMPLATE": UNION_CARD_TEMPLATE,
        "UNION_SOURCE_ITEM": UNION_SOURCE_ITEM,
        "UNION_SOURCE_JOINER": UNION_SOURCE_JOINER,
    }
)
"""Textos públicos nuevos de la ficha, por nombre de constante. Huella propia."""

UNION_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 10),
    validation_url="https://github.com/murcialito/paso-comun/issues/759#issuecomment-7598493068",
    text_hash="d2896ba2a848d1cb7be193ddcdf84026a84087e1beacf57d7410be19c136a120",
)
"""Marca de aprobación del fundador de `UNION_TEXTS` (fecha, URL de su comentario y huella de
`compute_union_text_hash()`). None hasta que la dé: sin ella no se publican tramos unidos de tipo
`AUSENTE_EN_FUENTE` (CA10)."""

UNION_TEXTS_NOT_APPROVED: Final = (
    "unión por fuente de contraste: el texto de la ficha no tiene el visto bueno del fundador; "
    "los AUSENTE_EN_FUENTE no se unen"
)
"""Aviso fijo (sin ids) que la CLI imprime con la huella que hay que aprobar."""

UNION_RULE_TEXT: Final = (
    "Se unen en una feature los tramos AUSENTE_EN_FUENTE o SOLAPE del mismo criterio, geometría, "
    "tramo, trazado A y procedencia que solo difieren en la fuente de contraste (catastro_vt, "
    "ign_red_transporte), si coinciden el estado jurídico, la cita del callejero, el "
    "planeamiento, los textos fijos de la ficha y las filas de capa de la convergencia. Conserva "
    "el id del origen cuya contraparte va primero en ese orden; los demás pasan a "
    "ids_anteriores. Confianza: la mayor de los orígenes. Imágenes y filas de ortofoto: las del "
    "primer origen con ventana. DESPLAZAMIENTO no se une (ADR 0133)."
)
"""`regla` del bloque `union_fuentes_contraste` del `.procedencia.json` (texto técnico, no es
ficha y no lleva marca)."""

UNION_RULE_TEXT_V2: Final = (
    UNION_RULE_TEXT
    + " Casi igualdad (ADR 0140): dos tramos AUSENTE_EN_FUENTE o SOLAPE de línea con la misma "
    "vía conocida, criterio, trazado A y procedencia y distinta fuente de contraste son "
    "candidatos si su solape mutuo con 10 m de tolerancia es >= 0,8 (EPSG:25830, muestreo a "
    "1 m); se unen si además su distancia de Hausdorff es <= 100 m y coinciden los mismos "
    "campos. Un grupo de candidatos solo se une si todos sus pares cumplen y no repiten fuente; "
    "si no, ninguno se une y se cuenta. La feature unida conserva la geometría, el tramo y el id "
    "del origen cuya contraparte va primero."
)
"""`regla` del `union_fuentes_contraste` @2 (#804): la de #759 más la casi igualdad. Texto
técnico: no es ficha y no lleva marca."""


def union_text_fingerprint() -> str:
    """Texto canónico de los textos aprobados: líneas `CLAVE|texto` ordenadas por clave."""
    return "\n".join(f"{key}|{UNION_TEXTS[key]}" for key in sorted(UNION_TEXTS))


def compute_union_text_hash() -> str:
    return hashlib.sha256(union_text_fingerprint().encode("utf-8")).hexdigest()


def union_texts_approved() -> bool:
    """Hay marca y su huella es la de los textos actuales."""
    validation = UNION_TEXT_VALIDATION
    return validation is not None and validation.text_hash == compute_union_text_hash()


def union_card_text(subject: tuple[str, str], counterparts: Sequence[tuple[str, str]]) -> str:
    """El texto de la ficha unida: `subject` y cada contraparte como (rótulo, año en texto)."""
    sources = UNION_SOURCE_JOINER.join(
        UNION_SOURCE_ITEM.format(fuente=label, anio=year) for label, year in counterparts
    )
    return UNION_CARD_TEMPLATE.format(fuente_a=subject[0], anio_a=subject[1], fuentes_b=sources)

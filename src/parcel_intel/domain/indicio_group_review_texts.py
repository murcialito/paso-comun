"""Textos de los grupos de tramos contenidos en la cola y la ficha del backoffice (historia #1026,
hija C de #1018; ADR 0170).

Son los textos que ve la revisora cuando dos tramos de la misma vía, vistos por dos fuentes, salen
como una sola entrada: la marca de la fila, el estado «en conflicto», «en 1 de 2 tramos» y los
avisos de la ficha (que usará la hija D). No hablan de corte, de ilegalidad ni de propietarios.

`INDICIO_GROUP_REVIEW_TEXTS` es la única fuente en Python; `TEXTOS_GRUPOS` de
`infra/revision-worker/public/js/config.js` es su copia exacta y un test las compara. La marca
`INDICIO_GROUP_REVIEW_TEXT_VALIDATION` (patrón `TextValidation`) la pone el fundador en la PR que
enciende los grupos (hija D, lección de #567): `CONFIG.grupos.activo` es `true` solo si hay marca
y su huella es la de los textos de hoy (un test lo comprueba). Mientras falte, queda `None` y el
interruptor, apagado. Solo stdlib.
"""

import hashlib
from typing import Final

from parcel_intel.domain.public_card import TextValidation, banned_words_in

INDICIO_GROUP_REVIEW_TEXTS: Final[dict[str, str]] = {
    "marca_fila": "2 fuentes",
    "titulo": "Mismo trozo visto por dos fuentes",
    "cuerpo": (
        "Este tramo de {corto} queda casi entero (90 % o más) a 10 m o menos de otro tramo "
        "de {largo} de la misma vía, que sale de comparar con otra fuente. Se revisan "
        "juntos: tu decisión se registra en los dos."
    ),
    "en_1_de_2": (
        "Tu decisión está registrada en uno solo de los dos tramos. "
        "Al confirmar se registra en los dos."
    ),
    "conflicto_propio": (
        "Tus decisiones sobre los dos tramos no coinciden. "
        "Decide de nuevo: la nueva se registra en los dos."
    ),
    "conflicto_personas": (
        "Hay decisiones distintas sobre los dos tramos de este grupo. "
        "Resuélvelo desde la ficha de cada tramo."
    ),
    "tramo_saltado": (
        "Uno de los dos tramos ya tenía la revisión completa: "
        "la decisión se ha registrado solo en el otro."
    ),
    "incompleto_fila": "en 1 de 2 tramos",
    "estado_conflicto": "En conflicto",
    "estado_conflicto_corto": "en conflicto",
}
"""Todos los textos, por clave; todos entran en la huella. `{corto}` y `{largo}` llevan la
longitud de cada tramo. Los tres últimos (`incompleto_fila`, `estado_conflicto` y
`estado_conflicto_corto`) los añade la hija C para la fila de la cola y el resumen; hay que
enseñárselos al fundador junto con los demás."""

INDICIO_GROUP_REVIEW_TEXT_VALIDATION: TextValidation | None = None
"""Marca de aprobación del fundador de `INDICIO_GROUP_REVIEW_TEXTS`. Vacía hasta que la dé en la
PR de la hija D; encender `CONFIG.grupos.activo` exige que su huella sea la de los textos."""


class IndicioGroupReviewTextsError(ValueError):
    """Los textos no se pueden desplegar. `reason` no repite ningún texto."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def indicio_group_review_text_fingerprint() -> str:
    """Texto canónico de los textos: líneas `clave|texto` ordenadas por clave."""
    return "\n".join(
        f"{key}|{INDICIO_GROUP_REVIEW_TEXTS[key]}" for key in sorted(INDICIO_GROUP_REVIEW_TEXTS)
    )


def compute_indicio_group_review_text_hash() -> str:
    return hashlib.sha256(indicio_group_review_text_fingerprint().encode("utf-8")).hexdigest()


def indicio_group_review_text_problems() -> tuple[str, ...]:
    """Claves de los textos con una palabra vetada (`banned_words_in`); nunca el texto."""
    return tuple(
        f"{key}: texto con una palabra vetada"
        for key in sorted(INDICIO_GROUP_REVIEW_TEXTS)
        if banned_words_in(INDICIO_GROUP_REVIEW_TEXTS[key])
    )


class _Current:
    """Marcador: usar la marca vigente del módulo."""


_CURRENT: Final = _Current()


def check_indicio_group_review_texts(
    validation: TextValidation | None | _Current = _CURRENT,
) -> None:
    """`IndicioGroupReviewTextsError` si los textos llevan una palabra vetada, no hay marca o su
    huella no es la de los textos. Sin argumento lee la marca del módulo al llamar."""
    problems = indicio_group_review_text_problems()
    if problems:
        raise IndicioGroupReviewTextsError(problems[0])
    mark = INDICIO_GROUP_REVIEW_TEXT_VALIDATION if isinstance(validation, _Current) else validation
    if mark is None:
        raise IndicioGroupReviewTextsError(
            "textos de los grupos de tramos sin marca de validación del fundador"
        )
    if mark.text_hash != compute_indicio_group_review_text_hash():
        raise IndicioGroupReviewTextsError(
            "textos de los grupos de tramos distintos de los aprobados: pide un visto bueno nuevo"
        )

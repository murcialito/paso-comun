"""Textos del cruce de cauce en la cola y la ficha del backoffice (historia #1011, hija de #1006,
ADR 0169 §5; el resto del CA5 de #1010).

Son los textos que ve la revisora: el rótulo de la fila de la cola, el título y el motivo de la
sección de la ficha, el cauce sin nombre, los metros y la nota de error. No hablan de corte, de
ilegalidad ni de propietarios: señalan que el eje cae dentro del cauce de un río y que puede ser
un vado, un puente o un cauce que ha cambiado de sitio.

`WATERCOURSE_CROSSING_REVIEW_TEXTS` es la única fuente en Python; `TEXTOS_CRUCE_CAUCE` de
`infra/revision-worker/public/js/config.js` es su copia exacta y un test las compara. La marca
`WATERCOURSE_CROSSING_REVIEW_TEXT_VALIDATION` (patrón `TextValidation`) la pone el fundador
(lección de #567): `CONFIG.cauces.activo` es `true` solo si hay marca y su huella es la de los
textos de hoy (un test lo comprueba). El armado del backoffice no consulta esta marca (lección
«sin bloqueo», #682). Solo stdlib.

Cruce transversal (historia #1022, hija de #1017): `WATERCOURSE_TRAVERSAL_REVIEW_TEXTS` y su marca
`WATERCOURSE_TRAVERSAL_REVIEW_TEXT_VALIDATION` son aparte, para que la marca del cruce «a lo largo»
no se invalide. `TEXTOS_CRUCE_CAUCE_TRANSVERSAL` de `config.js` es su copia exacta, con `{cauce}`
en lugar de `[cauce]`, y `CONFIG.cauces.transversal.activo` va a la par con su marca.
"""

import hashlib
from datetime import date
from typing import Final

from parcel_intel.domain.public_card import TextValidation, banned_words_in

WATERCOURSE_CROSSING_REVIEW_TEXTS: Final[dict[str, str]] = {
    "titulo": "Cruce de cauce",
    "motivo": (
        "El eje cae dentro del cauce de un río: puede ser un vado o un puente, "
        "o el cauce haber cambiado de sitio"
    ),
    "rotulo_cola": "Cruce de cauce",
    "cauce_sin_nombre": "cauce sin nombre",
    "metros": "{metros} m del eje dentro del cauce ({porcentaje} % del tramo)",
    "error_cola": (
        "No se pudo leer el fichero de cruces de cauce: la cola va en su orden de siempre"
    ),
}
"""Todos los textos, por clave; todos entran en la huella."""

WATERCOURSE_CROSSING_REVIEW_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 25),
    validation_url="sesión local del fundador (2026-12-25); constancia en #1006 y #1011",
    text_hash="ef72f5e671e90e01c0bad3a692c6c70f420c8ee06f8b40d1dde249e3fdad3f21",
)
"""Marca de aprobación del fundador de `WATERCOURSE_CROSSING_REVIEW_TEXTS`: la dio el 2026-12-25
en una sesión local, con los textos y los umbrales (0,5 y 50 m, `THRESHOLDS_VALIDATED`) a la
vista. Encender `CONFIG.cauces.activo` exige que su huella sea la de los textos de hoy."""

WATERCOURSE_TRAVERSAL_REVIEW_TEXTS: Final[dict[str, str]] = {
    "rotulo_cola": "Cruce de cauce (transversal)",
    "motivo": (
        "La vía cruza el río o arroyo {cauce} de lado a lado sin que haya un camino "
        "cartografiado en la orilla. Es lo normal donde no hay puente ni vado: "
        "compruébalo antes de darlo por corte."
    ),
    "motivo_sin_nombre": (
        "La vía cruza el río o arroyo de lado a lado sin que haya un camino "
        "cartografiado en la orilla. Es lo normal donde no hay puente ni vado: "
        "compruébalo antes de darlo por corte."
    ),
}
"""Textos del cruce transversal, por clave; todos entran en su huella. `{cauce}` es el nombre del
cauce; `motivo_sin_nombre` es el mismo texto sin él, para el cauce sin nombre."""

WATERCOURSE_TRAVERSAL_REVIEW_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 25),
    validation_url="sesión local del fundador (2026-12-25); constancia en #1017",
    text_hash="fbaf50e9edaae59b46e3ab4ec26715a4f772a716f19983fe8cb487e1c5fb5e13",
)
"""Marca de aprobación del fundador de `WATERCOURSE_TRAVERSAL_REVIEW_TEXTS`: dio el rótulo y el
motivo con nombre el 2026-12-25 en una sesión local (último comentario de #1017). La variante sin
nombre es el mismo texto sin «{cauce}», entra en la huella y se le enseña en la PR de #1022.
Encender `CONFIG.cauces.transversal.activo` exige que su huella sea la de los textos de hoy."""


class WatercourseCrossingReviewTextsError(ValueError):
    """Los textos no se pueden desplegar. `reason` no repite ningún texto."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def watercourse_crossing_review_text_fingerprint() -> str:
    """Texto canónico de los textos: líneas `clave|texto` ordenadas por clave."""
    return "\n".join(
        f"{key}|{WATERCOURSE_CROSSING_REVIEW_TEXTS[key]}"
        for key in sorted(WATERCOURSE_CROSSING_REVIEW_TEXTS)
    )


def compute_watercourse_crossing_review_text_hash() -> str:
    return hashlib.sha256(
        watercourse_crossing_review_text_fingerprint().encode("utf-8")
    ).hexdigest()


def watercourse_crossing_review_text_problems() -> tuple[str, ...]:
    """Claves de los textos con una palabra vetada (`banned_words_in`); nunca el texto."""
    return tuple(
        f"{key}: texto con una palabra vetada"
        for key in sorted(WATERCOURSE_CROSSING_REVIEW_TEXTS)
        if banned_words_in(WATERCOURSE_CROSSING_REVIEW_TEXTS[key])
    )


class _Current:
    """Marcador: usar la marca vigente del módulo."""


_CURRENT: Final = _Current()


def check_watercourse_crossing_review_texts(
    validation: TextValidation | None | _Current = _CURRENT,
) -> None:
    """`WatercourseCrossingReviewTextsError` si los textos llevan una palabra vetada, no hay
    marca o su huella no es la de los textos. Sin argumento lee la marca del módulo al llamar
    (así un test puede sustituirla)."""
    problems = watercourse_crossing_review_text_problems()
    if problems:
        raise WatercourseCrossingReviewTextsError(problems[0])
    mark = (
        WATERCOURSE_CROSSING_REVIEW_TEXT_VALIDATION
        if isinstance(validation, _Current)
        else validation
    )
    if mark is None:
        raise WatercourseCrossingReviewTextsError(
            "textos del cruce de cauce sin marca de validación del fundador"
        )
    if mark.text_hash != compute_watercourse_crossing_review_text_hash():
        raise WatercourseCrossingReviewTextsError(
            "textos del cruce de cauce distintos de los aprobados: pide un visto bueno nuevo"
        )


def watercourse_traversal_review_text_fingerprint() -> str:
    """Texto canónico de los textos del transversal: líneas `clave|texto` ordenadas por clave."""
    return "\n".join(
        f"{key}|{WATERCOURSE_TRAVERSAL_REVIEW_TEXTS[key]}"
        for key in sorted(WATERCOURSE_TRAVERSAL_REVIEW_TEXTS)
    )


def compute_watercourse_traversal_review_text_hash() -> str:
    return hashlib.sha256(
        watercourse_traversal_review_text_fingerprint().encode("utf-8")
    ).hexdigest()


def watercourse_traversal_review_text_problems() -> tuple[str, ...]:
    """Claves de los textos del transversal con una palabra vetada; nunca el texto."""
    return tuple(
        f"{key}: texto con una palabra vetada"
        for key in sorted(WATERCOURSE_TRAVERSAL_REVIEW_TEXTS)
        if banned_words_in(WATERCOURSE_TRAVERSAL_REVIEW_TEXTS[key])
    )


def check_watercourse_traversal_review_texts(
    validation: TextValidation | None | _Current = _CURRENT,
) -> None:
    """Como `check_watercourse_crossing_review_texts`, para los textos del transversal."""
    problems = watercourse_traversal_review_text_problems()
    if problems:
        raise WatercourseCrossingReviewTextsError(problems[0])
    mark = (
        WATERCOURSE_TRAVERSAL_REVIEW_TEXT_VALIDATION
        if isinstance(validation, _Current)
        else validation
    )
    if mark is None:
        raise WatercourseCrossingReviewTextsError(
            "textos del cruce transversal sin marca de validación del fundador"
        )
    if mark.text_hash != compute_watercourse_traversal_review_text_hash():
        raise WatercourseCrossingReviewTextsError(
            "textos del cruce transversal distintos de los aprobados: pide un visto bueno nuevo"
        )

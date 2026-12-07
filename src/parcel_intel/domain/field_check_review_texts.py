"""Textos de la «Comprobación de campo» de las fichas del backoffice (historia #657, ADR 0123 §5).

Son los textos que ve la revisora al registrar lo que ha visto sobre el terreno: título, rótulos,
el aviso de que las fotos no se suben (solo se anota su nombre) y los mensajes fijos por código de
error de la API. No dicen que el camino sea público ni nada sobre la finca, y no usan lenguaje de
dictamen.

`FIELD_CHECK_REVIEW_TEXTS` es la única fuente en Python; `TEXTOS_CAMPO` de
`infra/revision-worker/public/js/config.js` es su copia, y un test las compara. La marca
`FIELD_CHECK_REVIEW_TEXT_VALIDATION` (patrón `TextValidation`) la pone el fundador tras ver los
textos exactos en la PR de #657 (lección de #567); mientras sea `None`, `CONFIG.campo.activo` de
`config.js` tiene que seguir en `false` (un test lo comprueba) y la sección no se pinta. Solo
stdlib.
"""

import hashlib
from datetime import date
from typing import Final

from parcel_intel.domain.public_card import TextValidation, banned_words_in

FIELD_CHECK_REVIEW_TEXTS: Final[dict[str, str]] = {
    "titulo": "Comprobación de campo",
    "intro": (
        "Apunta lo que has visto sobre el terreno. "
        "Es un dato aparte de tu decisión y no la cambia. Solo lo ves tú."
    ),
    "resultado_rotulo": "Resultado de la visita",
    "resultado_comprobado_en_campo": "Comprobado en campo",
    "resultado_no_comprobable": "No se pudo comprobar",
    "fecha_rotulo": "Fecha de la visita",
    "nota_rotulo": "Nota (opcional)",
    "nota_contador": "{n} de 1000",
    "fotos_rotulo": "Nombres de las fotos (opcional, uno por línea)",
    "fotos_aviso": (
        "Las fotos no se suben aquí: se guardan en tu móvil o en el repositorio privado "
        "y aquí solo se anota su nombre."
    ),
    "guardar": "Guardar comprobación",
    "guardando": "Guardando…",
    "propio_sin": "Todavía no has registrado ninguna comprobación de este elemento.",
    "propio_vigente": "Tu última comprobación: ",
    "propio_caducada": "Tu última comprobación es de una evidencia anterior y ya no vale: ",
    "registrada": "Comprobación registrada: ",
    "falta_resultado": "Elige un resultado antes de guardar.",
    "fecha_no_valida": "La fecha no es válida. Elige el día de la visita.",
    "nota_larga": "La nota pasa de 1000 caracteres. Acórtala antes de guardar.",
    "fotos_muchas": "Hay más de 10 nombres de foto. Deja 10 como máximo.",
    "fotos_nombre": (
        "Un nombre de foto no es válido: usa solo letras, números, punto, guion y guion bajo, "
        "y acaba en .jpg, .jpeg, .png o .heic."
    ),
    "error_huella_caducada": (
        "La evidencia de este elemento ha cambiado desde que abriste la ficha. "
        "No se ha registrado la comprobación: recarga la página y vuelve a intentarlo."
    ),
    "error_nota_no_valida": (
        "La nota no es válida: debe tener texto, no pasar de 1000 caracteres y no contener "
        "referencias de parcela ni otros datos que no se admiten. "
        "No se ha registrado la comprobación."
    ),
    "error_fotos_no_validas": (
        "Los nombres de foto no son válidos. No se ha registrado la comprobación."
    ),
    "error_fecha_no_valida": (
        "La fecha no es válida: no puede ser anterior a 2026 ni posterior a mañana. "
        "No se ha registrado la comprobación."
    ),
    "error_conflicto": (
        "Otra petición se cruzó con la tuya y no se ha registrado la comprobación. "
        "Vuelve a intentarlo."
    ),
    "error_sin_permiso": "Tu sesión no puede registrar comprobaciones. No se ha registrado nada.",
    "error_red": (
        "No se pudo contactar con el servidor. No se sabe si se registró la comprobación: "
        "recarga la página y mira tu última comprobación antes de repetirla."
    ),
    "error_general": (
        "El servidor no pudo registrar la comprobación. Recarga la página y vuelve a intentarlo."
    ),
    "error_lectura": (
        "No se pudo leer tu última comprobación. Puedes registrar una nueva igualmente."
    ),
}
"""Todos los textos nuevos, por clave; todos entran en la huella."""

FIELD_CHECK_REVIEW_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 7),
    validation_url="https://github.com/murcialito/paso-comun/issues/657#issuecomment-7477878289",
    text_hash="904bfb8e31f8a47ab5b2caf49e39eda6ce12bba63229ab685cba5ffb1120e5ea",
)
"""Marca de aprobación del fundador de `FIELD_CHECK_REVIEW_TEXTS` (2026-12-07). Encender la
sección (`CONFIG.campo.activo = true`) exige que su huella sea la de los textos de hoy."""


class FieldCheckReviewTextsError(ValueError):
    """Los textos no se pueden desplegar. `reason` no repite ningún texto."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def field_check_review_text_fingerprint() -> str:
    """Texto canónico de los textos: líneas `clave|texto` ordenadas por clave."""
    return "\n".join(
        f"{key}|{FIELD_CHECK_REVIEW_TEXTS[key]}" for key in sorted(FIELD_CHECK_REVIEW_TEXTS)
    )


def compute_field_check_review_text_hash() -> str:
    return hashlib.sha256(field_check_review_text_fingerprint().encode("utf-8")).hexdigest()


def field_check_review_text_problems() -> tuple[str, ...]:
    """Claves de los textos con una palabra vetada (`banned_words_in`); nunca el texto."""
    return tuple(
        f"{key}: texto con una palabra vetada"
        for key in sorted(FIELD_CHECK_REVIEW_TEXTS)
        if banned_words_in(FIELD_CHECK_REVIEW_TEXTS[key])
    )


class _Current:
    """Marcador: usar la marca vigente del módulo."""


_CURRENT: Final = _Current()


def check_field_check_review_texts(
    validation: TextValidation | None | _Current = _CURRENT,
) -> None:
    """`FieldCheckReviewTextsError` si los textos llevan una palabra vetada, no hay marca o su
    huella no es la de los textos. Sin argumento lee la marca del módulo en el momento de
    llamar (así un test puede sustituirla)."""
    problems = field_check_review_text_problems()
    if problems:
        raise FieldCheckReviewTextsError(problems[0])
    mark = FIELD_CHECK_REVIEW_TEXT_VALIDATION if isinstance(validation, _Current) else validation
    if mark is None:
        raise FieldCheckReviewTextsError(
            "textos de la comprobación de campo sin marca de validación del fundador"
        )
    if mark.text_hash != compute_field_check_review_text_hash():
        raise FieldCheckReviewTextsError(
            "textos de la comprobación de campo distintos de los aprobados: "
            "pide un visto bueno nuevo"
        )

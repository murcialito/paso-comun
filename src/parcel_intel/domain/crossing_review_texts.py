"""Textos de los cruces con infraestructura en el backoffice (historia #747, hija de #737).

Son los textos que ve la revisora en la ficha del indicio y en la página de cruces del municipio:
títulos, rótulos, la nota fija de #706 y los mensajes de error. No afirman que haya ninguna
infracción ni dicen nada de la finca: señalan un cruce con suelo de infraestructuras y piden
revisar si hay paso habilitado.

`CROSSING_REVIEW_TEXTS` es la única fuente en Python; `TEXTOS_CRUCES` de
`infra/revision-worker/public/js/config.js` es su copia, y un test las compara. La nota es
`INFRASTRUCTURE_CROSSING_NOTE` (`planning_stretch.py`). La marca `CROSSING_REVIEW_TEXT_VALIDATION`
(patrón `TextValidation`) la pone el fundador tras ver los textos exactos en la PR de #747
(lección de #567); mientras sea `None`, `CONFIG.cruces.activo` de `config.js` tiene que seguir en
`false` (un test lo comprueba) y nada se pinta ni se pide. El armado del backoffice no consulta
esta marca (lección «sin bloqueo», #682). Solo stdlib.
"""

import hashlib
from datetime import date
from typing import Final

from parcel_intel.domain.planning_stretch import INFRASTRUCTURE_CROSSING_NOTE
from parcel_intel.domain.public_card import TextValidation, banned_words_in

CROSSING_REVIEW_TEXTS: Final[dict[str, str]] = {
    "titulo": "Cruces con infraestructura",
    "intro": (
        "Partes de este indicio que cruzan suelo reservado a infraestructuras en el planeamiento "
        "(una autovía, un ferrocarril u otra). Se retiraron del visor y solo se ven aquí."
    ),
    "nota": INFRASTRUCTURE_CROSSING_NOTE,
    "rotulo_via": "Vía",
    "rotulo_km": "Cruce en km",
    "rotulo_metros": "Metros en el cruce",
    "sin_via": "Sin eje sobre una vía",
    "error_seccion": (
        "No se pudieron mostrar los cruces con infraestructura de este municipio: "
        "el fichero de cruces no es válido."
    ),
    "pagina_titulo": "Cruces con infraestructura del municipio",
    "pagina_nota": (
        "Todos los cruces con suelo de infraestructuras de este municipio, también los de los "
        "indicios retirados enteros del visor. Solo se ven: no se decide sobre ellos."
    ),
    "pagina_cargando": "Cargando los cruces con infraestructura…",
    "pagina_error": (
        "No se pudo mostrar la página de cruces: el municipio no es válido o el fichero de "
        "cruces no es válido."
    ),
    "pagina_sin_cruces": "Este municipio no tiene cruces con infraestructura en este despliegue.",
    "retirado_entero": "Indicio retirado entero del visor",
    "ver_ficha": "Abrir la ficha del tramo",
    "enlace_cola": "Cruces con infraestructura de este municipio",
    "volver_a_indicios": "Volver a la lista de indicios",
}
"""Todos los textos nuevos, por clave; todos entran en la huella."""

CROSSING_REVIEW_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 10),
    validation_url="https://github.com/murcialito/paso-comun/issues/747#issuecomment-7587443131",
    text_hash="cbce2a8d7f38ea703040e7625cae4c9c758be4897182609754d6fa814ad56744",
)
"""Marca de aprobación del fundador de `CROSSING_REVIEW_TEXTS`: la dio el 2026-12-10 (comentario de
#747). Encender la sección (`CONFIG.cruces.activo = true`) exige que su huella sea la
de los textos de hoy."""


class CrossingReviewTextsError(ValueError):
    """Los textos no se pueden desplegar. `reason` no repite ningún texto."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def crossing_review_text_fingerprint() -> str:
    """Texto canónico de los textos: líneas `clave|texto` ordenadas por clave."""
    return "\n".join(f"{key}|{CROSSING_REVIEW_TEXTS[key]}" for key in sorted(CROSSING_REVIEW_TEXTS))


def compute_crossing_review_text_hash() -> str:
    return hashlib.sha256(crossing_review_text_fingerprint().encode("utf-8")).hexdigest()


def crossing_review_text_problems() -> tuple[str, ...]:
    """Claves de los textos con una palabra vetada (`banned_words_in`); nunca el texto."""
    return tuple(
        f"{key}: texto con una palabra vetada"
        for key in sorted(CROSSING_REVIEW_TEXTS)
        if banned_words_in(CROSSING_REVIEW_TEXTS[key])
    )


class _Current:
    """Marcador: usar la marca vigente del módulo."""


_CURRENT: Final = _Current()


def check_crossing_review_texts(
    validation: TextValidation | None | _Current = _CURRENT,
) -> None:
    """`CrossingReviewTextsError` si los textos llevan una palabra vetada, no hay marca o su
    huella no es la de los textos. Sin argumento lee la marca del módulo en el momento de
    llamar (así un test puede sustituirla)."""
    problems = crossing_review_text_problems()
    if problems:
        raise CrossingReviewTextsError(problems[0])
    mark = CROSSING_REVIEW_TEXT_VALIDATION if isinstance(validation, _Current) else validation
    if mark is None:
        raise CrossingReviewTextsError(
            "textos de los cruces con infraestructura sin marca de validación del fundador"
        )
    if mark.text_hash != compute_crossing_review_text_hash():
        raise CrossingReviewTextsError(
            "textos de los cruces con infraestructura distintos de los aprobados: "
            "pide un visto bueno nuevo"
        )


CROSSING_ORIGIN_TEXTS: Final[dict[str, str]] = {
    "origen_red_ign": "Cruce con infraestructura (red del IGN)",
    "nota_red_ign": (
        "Parte del indicio dentro de una glorieta o en un cruce corto con una carretera de la "
        "red de transporte del IGN. Se retiró del visor y solo se ve aquí: revisar si hay paso "
        "habilitado."
    ),
    "origen_planeamiento": "Suelo de infraestructuras del planeamiento",
}
"""Textos del origen de cada cruce (#852, ADR 0150 §5), en su propio diccionario para no caducar
la marca de `CROSSING_REVIEW_TEXTS`. `TEXTOS_CRUCES_ORIGEN` de `config.js` es su copia."""

CROSSING_ORIGIN_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 22),
    validation_url="#852 issuecomment-7965339658",
    text_hash="60d08cfe72e7a950d40f007b1610875836a417256e0d95a0f754d7e4e8085ece",
)
"""Marca de aprobación del fundador de `CROSSING_ORIGIN_TEXTS`: la dio el 2026-12-22 en el chat
(constancia en la #852). `CONFIG.cruces.redIgn.activo` de `config.js` va a la par (un test lo
comprueba): con la marca puesta, los cruces `red_ign` se pintan y se cuentan; si fuera `None`,
tendría que estar en `false`."""


def crossing_origin_text_fingerprint() -> str:
    """Texto canónico de los textos de origen: líneas `clave|texto` ordenadas por clave."""
    return "\n".join(f"{key}|{CROSSING_ORIGIN_TEXTS[key]}" for key in sorted(CROSSING_ORIGIN_TEXTS))


def compute_crossing_origin_text_hash() -> str:
    return hashlib.sha256(crossing_origin_text_fingerprint().encode("utf-8")).hexdigest()


def crossing_origin_text_problems() -> tuple[str, ...]:
    """Claves de los textos de origen con una palabra vetada; nunca el texto."""
    return tuple(
        f"{key}: texto con una palabra vetada"
        for key in sorted(CROSSING_ORIGIN_TEXTS)
        if banned_words_in(CROSSING_ORIGIN_TEXTS[key])
    )


def check_crossing_origin_texts(
    validation: TextValidation | None | _Current = _CURRENT,
) -> None:
    """`CrossingReviewTextsError` si los textos de origen llevan una palabra vetada, no hay marca
    o su huella no es la de los textos. Sin argumento lee la marca del módulo al llamar."""
    problems = crossing_origin_text_problems()
    if problems:
        raise CrossingReviewTextsError(problems[0])
    mark = CROSSING_ORIGIN_TEXT_VALIDATION if isinstance(validation, _Current) else validation
    if mark is None:
        raise CrossingReviewTextsError(
            "textos del origen de los cruces sin marca de validación del fundador"
        )
    if mark.text_hash != compute_crossing_origin_text_hash():
        raise CrossingReviewTextsError(
            "textos del origen de los cruces distintos de los aprobados: pide un visto bueno nuevo"
        )

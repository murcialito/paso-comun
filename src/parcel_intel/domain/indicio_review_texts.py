"""Textos nuevos de la cola y la ficha de los indicios del backoffice (historia #567, ADR 0107 §8).

Son los textos que ve la revisora y que no existen ya en `TEXTOS` de la ficha del candidato:
títulos de las páginas y de las secciones propias del indicio, «sin paquetes desplegados» y los
rótulos de la cola. Los textos de la ficha publicada (etiqueta, texto, aviso, rótulo del tramo,
estado jurídico, imágenes) llegan en el paquete, ya aprobados, y no están aquí.

`INDICIO_REVIEW_TEXTS` es la única fuente en Python; `TEXTOS_INDICIOS` de
`infra/revision-worker/public/js/config.js` es su copia, y un test las compara. La marca
`INDICIO_REVIEW_TEXT_VALIDATION` (patrón `TextValidation`) la pone el fundador tras ver los textos
exactos en la issue #567; sin ella, o con otra huella, `armar-backoffice --municipio-indicios`
sale con 1 sin escribir nada. Solo stdlib.
"""

import hashlib
from datetime import date
from typing import Final

from parcel_intel.domain.public_card import TextValidation, banned_words_in

INDICIO_REVIEW_TEXTS: Final[dict[str, str]] = {
    "cola_titulo": "Indicios publicados a revisar",
    "cola_nota": (
        "Cola de los indicios que se publican en el visor, en el orden del fichero publicado. "
        "Cada tramo es un indicio a verificar; el estado es el tuyo."
    ),
    "cola_cargando": "Cargando la cola de indicios…",
    "sin_paquetes": "Sin paquetes desplegados",
    "col_tramo": "Tramo",
    "col_tipo": "Tipo",
    "sin_eje": "Sin eje: ",
    "sin_eje_cola": "Sin eje sobre una vía (el motivo, en la ficha)",
    "muy_corto": "muy corto",
    "rotulo_via": "Vía",
    "rotulo_km": "Tramo en km",
    "si": "sí",
    "enlace_a_indicios": "Indicios publicados",
    "enlace_a_candidatos": "Tramos a verificar (candidatos)",
    "ficha_titulo": "Tramo de indicio",
    "ficha_cargando": "Cargando la evidencia del indicio…",
    "ficha_error": (
        "No se pudo mostrar la ficha de este indicio: el enlace no es válido o su paquete de "
        "evidencia no está en este despliegue o no corresponde a la lista."
    ),
    "volver_a_indicios": "Volver a la lista de indicios",
    "seccion_ficha": "Ficha publicada",
    "seccion_tramo": "Tramo sobre la vía",
    "seccion_convergencia": "Convergencia de fuentes",
    "seccion_estado_juridico": "Estado jurídico de la vía",
    "seccion_imagenes": "Antes y ahora",
    "seccion_mapa": "Mapa del tramo y su entorno",
    "seccion_evidencia": "Fuentes de la evidencia",
    "capa_tramo": "Tramo del indicio",
    "capa_vias_pecuarias": "Vías pecuarias publicadas cerca",
    "capa_camino_actual": "Camino actual publicado cerca",
    "sin_estado_juridico": "Este indicio no lleva estado jurídico publicado.",
    "sin_imagenes": "Este indicio no lleva imágenes de comparación publicadas.",
}
"""Todos los textos nuevos, por clave; todos entran en la huella."""

INDICIO_REVIEW_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 6),
    validation_url="https://github.com/murcialito/paso-comun/issues/567#issuecomment-7455100646",
    text_hash="8287ddfaffb0e09ec8ddd5154e060fd442c76bf6cbd1c59af7bd19a5415119ec",
)
"""Marca de aprobación del fundador de `INDICIO_REVIEW_TEXTS` (visto bueno del 2026-12-06, CA5)."""


class IndicioReviewTextsError(ValueError):
    """Los textos no se pueden desplegar. `reason` no repite ningún texto."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def indicio_review_text_fingerprint() -> str:
    """Texto canónico de los textos: líneas `clave|texto` ordenadas por clave."""
    return "\n".join(f"{key}|{INDICIO_REVIEW_TEXTS[key]}" for key in sorted(INDICIO_REVIEW_TEXTS))


def compute_indicio_review_text_hash() -> str:
    return hashlib.sha256(indicio_review_text_fingerprint().encode("utf-8")).hexdigest()


def indicio_review_text_problems() -> tuple[str, ...]:
    """Claves de los textos con una palabra vetada (`banned_words_in`); nunca el texto."""
    return tuple(
        f"{key}: texto con una palabra vetada"
        for key in sorted(INDICIO_REVIEW_TEXTS)
        if banned_words_in(INDICIO_REVIEW_TEXTS[key])
    )


class _Current:
    """Marcador: usar la marca vigente del módulo."""


_CURRENT: Final = _Current()


def check_indicio_review_texts(
    validation: TextValidation | None | _Current = _CURRENT,
) -> None:
    """`IndicioReviewTextsError` si los textos llevan una palabra vetada, no hay marca o su
    huella no es la de los textos. Sin argumento lee la marca del módulo en el momento de
    llamar (así un test puede sustituirla)."""
    problems = indicio_review_text_problems()
    if problems:
        raise IndicioReviewTextsError(problems[0])
    mark = INDICIO_REVIEW_TEXT_VALIDATION if isinstance(validation, _Current) else validation
    if mark is None:
        raise IndicioReviewTextsError(
            "textos de la ficha de indicios sin marca de validación del fundador"
        )
    if mark.text_hash != compute_indicio_review_text_hash():
        raise IndicioReviewTextsError(
            "textos de la ficha de indicios distintos de los aprobados: pide un visto bueno nuevo"
        )

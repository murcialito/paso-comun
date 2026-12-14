"""Textos nuevos de la cola y la ficha de los indicios de franja del backoffice (#774, ADR 0135 §7).

Son los textos que ve la revisora y que no existen ya en `TEXTOS` ni en `TEXTOS_NAVEGACION`: títulos
de la cola y de la ficha, rótulos de las columnas y de las secciones propias de la franja, las
señales y las bandas de confianza en palabras, y los avisos de las imágenes de revisión. El texto
de la evidencia llega en el paquete, ya aprobado por #538, y no está aquí.

`STRIP_REVIEW_TEXTS` es la única fuente en Python; `TEXTOS_FRANJAS` de
`infra/revision-worker/public/js/config.js` es su copia, y un test las compara. La marca
`STRIP_REVIEW_TEXT_VALIDATION` (patrón `TextValidation`) la pone el fundador tras ver los textos
exactos en la issue #774; sin ella, o con otra huella, `armar-backoffice --municipio-franjas` sale
con 1 sin escribir nada. Solo stdlib.
"""

import hashlib
from datetime import date
from typing import Final

from parcel_intel.domain.public_card import TextValidation, banned_words_in

STRIP_REVIEW_TEXTS: Final[dict[str, str]] = {
    "cola_titulo": "Indicios de franja a revisar",
    "cola_nota": (
        "Cola de los indicios de franja del municipio, de mayor a menor confianza y, dentro de "
        "cada banda, de mayor a menor fracción afectada. Cada pieza es un indicio a verificar; "
        "el estado es el tuyo."
    ),
    "cola_cargando": "Cargando la cola de indicios de franja…",
    "cola_desconocida": (
        "No se pudo mostrar la cola: el municipio del enlace no es válido o no está en el ámbito."
    ),
    "sin_paquetes": "Sin paquetes de franjas desplegados",
    "col_franja": "Franja",
    "col_senal": "Señal",
    "col_afectada": "Fracción afectada",
    "volver_al_municipio": "Volver al municipio",
    "volver_a_municipios": "Ir a la lista de municipios",
    "enlace_a_franjas_n": "Indicios de franja a revisar ({n})",
    "ficha_titulo": "Indicio de franja",
    "ficha_cargando": "Cargando la evidencia del indicio de franja…",
    "ficha_error": (
        "No se pudo mostrar la ficha de este indicio de franja: el enlace no es válido o su "
        "paquete de evidencia no está en este despliegue o no corresponde a la lista."
    ),
    "volver_a_franjas": "Volver a la cola de indicios de franja",
    "seccion_resumen": "Resumen del indicio",
    "seccion_mapa": "Mapa de la pieza",
    "seccion_imagenes": "Antes y ahora",
    "seccion_procedencia": "Procedencia de los datos",
    "rotulo_senal": "Señal",
    "rotulo_tipo": "Tipo de vía",
    "rotulo_fraccion": "Fracción medida",
    "rotulo_afectada": "Fracción afectada",
    "rotulo_redistribucion": "Redistribución",
    "senal_estrechamiento_via_pecuaria": "Estrechamiento de la vía pecuaria",
    "senal_parcela_en_franja": "Parcela de camino en la franja",
    "confianza_alta": "Confianza alta",
    "confianza_media": "Confianza media",
    "confianza_baja": "Confianza baja",
    "porcentaje": "{n} %",
    "menos_de_uno": "menos del 1 %",
    "nota_indicio": (
        "Indicio a verificar sobre el terreno: la medida sale de datos públicos y puede no "
        "reflejar la realidad."
    ),
    "capa_pieza": "Pieza de la franja",
    "procedencia_senal": "Señal",
    "procedencia_capa": "Capa de vías pecuarias",
    "sin_imagenes": "Esta franja no lleva imágenes de revisión.",
    "aviso_imagenes": (
        "Imágenes de revisión: se piden al servicio oficial para el cuadro de la franja. No las "
        "ha revisado una persona y no se publican. Si un vuelo no cubre la zona, su hueco sale "
        "vacío."
    ),
    "imagenes_recortadas": "La franja es larga: solo se muestran sus primeras ventanas.",
    # Trozos retirados por #416 con señal de franja (#784, ADR 0138 §5).
    "origen_retirado": "Trozo retirado del mapa",
    "retirado_cola_nota": (
        "Los trozos retirados del mapa llevan su motivo. Decidir sobre uno es un registro "
        "interno: no publica nada."
    ),
    "retirado_ficha_titulo": "Trozo retirado con señal de franja",
    "retirado_seccion_resumen": "Resumen del trozo retirado",
    "retirado_seccion_mapa": "Mapa de la pieza y del trozo retirado",
    "seccion_senales": "Señales de franja que lo califican",
    "rotulo_motivo": "Motivo de la retirada",
    "rotulo_longitud": "Longitud del trozo",
    "rotulo_km": "Posición sobre el eje",
    "longitud_metros": "{n} m",
    "km_rango": "de {a} m a {b} m",
    "capa_trozo": "Trozo retirado",
    "procedencia_retirada": "Retirada del mapa",
    "rotulo_metodo_retirada": "Método",
    "rotulo_huella_publicacion": "Huella de la publicación",
    "aviso_sin_publicar": (
        "Esta decisión no publica nada: es un registro interno y no cambia el mapa ni la ficha "
        "de la vía."
    ),
    "nota_retirado": (
        "Indicio a verificar sobre el terreno: el trozo no se dibuja en el mapa público; la "
        "señal de franja sale de datos públicos y puede no reflejar la realidad."
    ),
    "boton_aprobar_retirado": "La señal de franja es real (a comprobar en campo)",
    "boton_rechazar_retirado": "Es calle urbana",
    "motivo_parcelacion_catalogada": (
        "Retirado del mapa por parcelación catalogada; señal de franja media o alta"
    ),
    "motivo_zona_edificada": "Retirado del mapa por zona edificada; señal de franja media o alta",
    "motivo_suelo_urbano": "Retirado del mapa por suelo urbano; señal de franja media o alta",
    "motivo_suelo_urbanizable": (
        "Retirado del mapa por suelo urbanizable; señal de franja media o alta"
    ),
}
"""Todos los textos nuevos, por clave; todos entran en la huella."""

STRIP_REVIEW_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 14),
    validation_url="https://github.com/murcialito/paso-comun/pull/812",
    text_hash="1760e6d8646baeb7cfd0b0ab698789119e39da9f8c6b22317da4ec9b4053fedf",
)
"""Marca de aprobación del fundador de `STRIP_REVIEW_TEXTS` (PR #812, 2026-12-14), que sustituye a
la de #789 al entrar los textos de los trozos retirados (#784, ADR 0138). Si cambia un texto,
cambia la huella y el armado con franjas deja de escribir hasta una marca nueva."""


class StripReviewTextsError(ValueError):
    """Los textos no se pueden desplegar. `reason` no repite ningún texto."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def strip_review_text_fingerprint() -> str:
    """Texto canónico de los textos: líneas `clave|texto` ordenadas por clave."""
    return "\n".join(f"{key}|{STRIP_REVIEW_TEXTS[key]}" for key in sorted(STRIP_REVIEW_TEXTS))


def compute_strip_review_text_hash() -> str:
    return hashlib.sha256(strip_review_text_fingerprint().encode("utf-8")).hexdigest()


def strip_review_text_problems() -> tuple[str, ...]:
    """Claves de los textos con una palabra vetada (`banned_words_in`); nunca el texto."""
    return tuple(
        f"{key}: texto con una palabra vetada"
        for key in sorted(STRIP_REVIEW_TEXTS)
        if banned_words_in(STRIP_REVIEW_TEXTS[key])
    )


class _Current:
    """Marcador: usar la marca vigente del módulo."""


_CURRENT: Final = _Current()


def check_strip_review_texts(
    validation: TextValidation | None | _Current = _CURRENT,
) -> None:
    """`StripReviewTextsError` si los textos llevan una palabra vetada, no hay marca o su huella
    no es la de los textos. Sin argumento lee la marca del módulo en el momento de llamar (así un
    test puede sustituirla)."""
    problems = strip_review_text_problems()
    if problems:
        raise StripReviewTextsError(problems[0])
    mark = STRIP_REVIEW_TEXT_VALIDATION if isinstance(validation, _Current) else validation
    if mark is None:
        raise StripReviewTextsError(
            "textos de la ficha de franjas sin marca de validación del fundador"
        )
    if mark.text_hash != compute_strip_review_text_hash():
        raise StripReviewTextsError(
            "textos de la ficha de franjas distintos de los aprobados: pide un visto bueno nuevo"
        )

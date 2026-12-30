"""Textos públicos de la capa `franjas` y su marca de aprobación — historia #538.

Aprobados por el fundador el 2026-12-02 en el comentario de la issue #538 citado en
`STRIP_INDICIO_TEXT_VALIDATION`. El texto canónico (`CLAVE|texto`, una línea por texto y en
orden fijo) incluye también los textos ya aprobados que se reutilizan tal cual (el aviso de
#16, la cita y la atribución de Catastro y las frases de modalidad de revisión de #244), para
fijarlos: cambiar cualquiera cambia la huella y exige otro visto bueno.

Vive aparte de `published_strip` para que `strip_signals` pueda citar las plantillas de
evidencia sin formar un ciclo de imports. Solo stdlib.
"""

import hashlib
from datetime import date

from parcel_intel.domain.public_card import CATASTRO_ATTRIBUTION, WARNING, TextValidation
from parcel_intel.domain.published_candidate import REVIEW_MODE_TEXTS
from parcel_intel.domain.strip_parcel_sources import PUBLIC_CATASTRO_CITATION

STRIP_LABEL = "Tramo por comprobar de la franja"
STRIP_TEXT = (
    "Posible ocupación parcial de la franja de la vía pecuaria, por comprobar sobre el terreno. "
    "Es una pista, no un dictamen."
)
STRIP_MEASURE_WARNING = (
    "La medida es una media de toda la pieza de la vía en este municipio: no dice en qué "
    "punto de la franja está."
)
WIDTH_EVIDENCE_TEMPLATE = (
    "Según Catastro, las parcelas de camino cubren el {porcentaje} de la superficie de la "
    "franja de esta vía en el municipio."
)
SIGPAC_EVIDENCE_TEMPLATE = (
    "Según SIGPAC, el {porcentaje} de la superficie de la franja de esta vía en el municipio "
    "coincide con recintos declarados de uso agrícola. El uso de SIGPAC es orientativo."
)
PARCEL_STRIP_EVIDENCE_TEMPLATE = (
    "Según Catastro, parte de la franja de esta vía en el municipio cae en parcelas que no "
    "figuran como camino. Está por comprobar, no es un dictamen."
)
"""Evidencia de `parcela_en_franja` (#446): sin porcentaje ni marcador; decisión del fundador
del 2026-12-05 (comentario de #446)."""
SIGPAC_ATTRIBUTION = (
    "Fuente de los datos: FONDO ESPAÑOL DE GARANTÍA AGRARIA O.A. (SIGPAC, CC BY 4.0). "
    "Datos transformados: medida propia sobre la franja, sin respaldo del FEGA."
)
BELOW_ONE_PERCENT = "menos del 1 %"
PERCENT_TEMPLATE = "{n} %"

STRIP_INDICIO_TEXT_VALIDATION = TextValidation(
    validated_by_founder=date(2026, 12, 30),
    validation_url="https://github.com/murcialito/paso-comun/issues/1125#issuecomment-8224352598",
    text_hash="fa1d6fb85bd82529d1f81b25d58c130b41ea6558ee077c9904bfa1ea71ab7ae7",
)
"""Marca del visto bueno del fundador (comentario de #538): fecha, URL y sha256 del texto
canónico de `strip_indicio_text_fingerprint`."""


def strip_indicio_text_fingerprint() -> str:
    """Texto canónico de lo que aprobó el fundador, en orden fijo."""
    return "\n".join(
        (
            f"ETIQUETA|{STRIP_LABEL}",
            f"TEXTO|{STRIP_TEXT}",
            f"AVISO_MEDIDA|{STRIP_MEASURE_WARNING}",
            f"EVIDENCIA_ESTRECHAMIENTO|{WIDTH_EVIDENCE_TEMPLATE}",
            f"EVIDENCIA_SIGPAC|{SIGPAC_EVIDENCE_TEMPLATE}",
            f"EVIDENCIA_PARCELA|{PARCEL_STRIP_EVIDENCE_TEMPLATE}",
            f"ATRIBUCION_SIGPAC|{SIGPAC_ATTRIBUTION}",
            f"PORCENTAJE|{PERCENT_TEMPLATE}",
            f"PORCENTAJE_MINIMO|{BELOW_ONE_PERCENT}",
            f"AVISO|{WARNING}",
            f"CITA_CATASTRO|{PUBLIC_CATASTRO_CITATION}",
            f"ATRIBUCION_CATASTRO|{CATASTRO_ATTRIBUTION}",
            f"REVISION_SIMPLE|{REVIEW_MODE_TEXTS['simple']}",
            f"REVISION_DOBLE|{REVIEW_MODE_TEXTS['doble']}",
            f"REVISION_DESEMPATE|{REVIEW_MODE_TEXTS['desempate']}",
        )
    )


def compute_strip_indicio_text_hash() -> str:
    return hashlib.sha256(strip_indicio_text_fingerprint().encode("utf-8")).hexdigest()


def strip_indicio_texts_approved(validation: TextValidation | None = None) -> bool:
    """La marca existe y su huella es la de los textos de hoy (sin argumento, la marca
    vigente del módulo, leída en cada llamada)."""
    mark = STRIP_INDICIO_TEXT_VALIDATION if validation is None else validation
    return mark.text_hash == compute_strip_indicio_text_hash()

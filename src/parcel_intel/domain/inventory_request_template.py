"""Modelo de solicitud del inventario de caminos (Ley 19/2013) — historia #249.

Plantilla fija con huecos (`[AYUNTAMIENTO]`, `[FIRMANTE]`, `[FECHA]`) que una asociación presenta
en su nombre. Pide solo el epígrafe de caminos del inventario general de bienes de la entidad
local y su cartografía (o la confirmación de que no existe). No se refiere a ningún tramo ni
finca. El texto no se publica hasta que una persona con criterio jurídico lo revisa: la revisión
fija la huella sha256 del texto (patrón del ADR 0047). Sin dependencias fuera de stdlib.
"""

import hashlib
import re
from dataclasses import dataclass
from datetime import date

from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.public_card import banned_words_in

PLACEHOLDER_TOWN_HALL = "[AYUNTAMIENTO]"
PLACEHOLDER_SIGNATORY = "[FIRMANTE]"
PLACEHOLDER_DATE = "[FECHA]"
PLACEHOLDERS = (PLACEHOLDER_TOWN_HALL, PLACEHOLDER_SIGNATORY, PLACEHOLDER_DATE)

PAGE_FILENAME = "modelo-solicitud-inventario.html"
PAGE_TITLE = "Modelo de solicitud del inventario de caminos"
LINK_LABEL = "Modelo de solicitud del inventario de caminos (para presentar por la asociación)"
NOTICE = (
    "Esto es un modelo. Lo presenta la asociación en su propio nombre, tras adaptarlo si lo "
    "estima oportuno. Paso Común no presenta ni registra ninguna solicitud."
)
LICENSE_NOTE = (
    "Texto del modelo de Paso Común, abierto bajo CC BY 4.0. Úsalo, adáptalo y compártelo "
    "citando la fuente: https://pasocomun.org/."
)

LAW_CITATION = (
    "Ley 19/2013, de 9 de diciembre, de transparencia, acceso a la información pública y "
    "buen gobierno"
)

BODY_PARAGRAPHS: tuple[str, ...] = (
    f"A la atención de {PLACEHOLDER_TOWN_HALL}.",
    (
        f"{PLACEHOLDER_SIGNATORY}, en nombre de la asociación que representa, y al amparo del "
        f"derecho de acceso a la información pública reconocido en la {LAW_CITATION}, SOLICITA:"
    ),
    (
        "1. Copia o consulta del epígrafe de caminos del inventario general de bienes y "
        "derechos de la entidad local, en su versión vigente."
    ),
    (
        "2. La cartografía asociada a ese epígrafe, si existe, en el formato en que obre en "
        "poder de la entidad local. Si no existiera, la confirmación expresa de que no existe."
    ),
    (
        "3. Si el epígrafe o su cartografía ya están publicados, bastará con indicar el enlace "
        "donde consultarlos."
    ),
    (
        "Se solicita que la información se facilite por medios electrónicos a la dirección de "
        "contacto de la asociación, en los plazos que establece la ley."
    ),
    f"En {PLACEHOLDER_TOWN_HALL}, a {PLACEHOLDER_DATE}.",
    f"Firmado: {PLACEHOLDER_SIGNATORY}.",
)

_PERSON_OR_COMPANY_RE = re.compile(
    r"\b(?:D\.|Dña\.|Don|Doña|S\.L\.|S\.A\.|S\.L\.U\.)(?=\s|$)|\b(?:tramo|finca|parcela|polígono)\b",
    re.IGNORECASE,
)


def text_fingerprint() -> str:
    return "\n".join((PAGE_TITLE, NOTICE, LINK_LABEL, *BODY_PARAGRAPHS, LICENSE_NOTE))


def text_hash() -> str:
    return hashlib.sha256(text_fingerprint().encode("utf-8")).hexdigest()


def text_problems(text: str | None = None) -> tuple[str, ...]:
    """Motivos por los que un texto no es admisible (vacío si lo es)."""
    body = text_fingerprint() if text is None else text
    problems: list[str] = []
    if banned_words_in(body):
        problems.append("palabra vetada")
    if CADASTRAL_REFERENCE_RE.search(body):
        problems.append("referencia catastral")
    if _PERSON_OR_COMPANY_RE.search(body):
        problems.append("referencia a una persona, sociedad, tramo o finca")
    return tuple(problems)


@dataclass(frozen=True)
class LegalReview:
    """Contenido de `revision_juridica.json`; no guarda el nombre de la persona revisora."""

    reviewed: bool
    review_date: date | None
    text_hash: str | None


class TextModifiedAfterReviewError(Exception):
    """La huella revisada no es la del texto vigente."""

    def __init__(self) -> None:
        super().__init__("texto modificado tras la revisión")


def is_publishable(review: LegalReview | None) -> bool:
    """`False` sin revisión o con `revisado` falso. `True` si la huella coincide; si no,
    `TextModifiedAfterReviewError`."""
    if review is None or not review.reviewed:
        return False
    if review.text_hash != text_hash():
        raise TextModifiedAfterReviewError
    return True

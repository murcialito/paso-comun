"""Divulgación del tipo de vía pecuaria publicada en `vias.json` — historia #522, ADR 0100.

Cada vía de `site/datos/vias.json` (#404, ADR 0083) lleva `divulgacion_tipo`: qué significa su
tipo (cañada, cordel, vereda, colada, lugares asociados) según el art. 4 de la Ley 3/1995, con
la cita `ley-3-1995-art-04` del catálogo normativo (ADR 0060).

- Clases cerradas por `DS_TIPO` (`TYPE_CLASS_BY_DS_TIPO`, que cubre exactamente
  `LIVESTOCK_TRAIL_TYPE_ROLE`); un tipo ausente o desconocido es `sin_dato`: no se infiere
  nada y no falla.
- Textos públicos aprobados por el fundador el 2026-12-02 en #522
  (`PUBLISHED_TYPE_TEXT_VALIDATION`). `render_type_text` es la única fuente del texto;
  cambiar una plantilla cambia la huella y exige un visto bueno nuevo.
- Las cifras van fijas en el texto y se atan a la línea literal del art. 4 del catálogo
  (`check_type_text_citation`): la línea de `LAW_PHRASES` debe estar entera en el texto
  consolidado y llevar la misma cifra en metros. Sin varas castellanas (opción A del fundador).
- No es la anchura de la vía: esa es `anchura_legal` (#469, ADR 0093), de su orden.

Solo stdlib y `domain`. Ningún motivo de error repite un valor del catálogo.
"""

import hashlib
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Literal, get_args

from parcel_intel.domain.inventory_official_width import LAW_CITATION_ID, LAW_PHRASES
from parcel_intel.domain.livestock_trail import LIVESTOCK_TRAIL_TYPE_ROLE
from parcel_intel.domain.normative_citation import (
    BOE_CONSOLIDATED_URL_PREFIX,
    NormativeCatalog,
    NormativeCitation,
)
from parcel_intel.domain.ownership_terms import OWNERSHIP_TERMS
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.public_card import TextValidation, banned_words_in

TypeTextClass = Literal[
    "canada", "cordel", "vereda", "colada", "colada_abrevadero", "lugar_asociado", "sin_dato"
]
TYPE_TEXT_CLASSES: tuple[TypeTextClass, ...] = get_args(TypeTextClass)
PUBLISHED_TYPE_TEXT_METHOD = "divulgacion_tipo_via@1"
TYPE_TEXT_CITATION_ID = LAW_CITATION_ID

# --- Textos públicos (aprobados por el fundador en #522, 2026-12-02) ------------------------
TYPE_TEXT_CANADA = (
    "Cañada: la Ley 3/1995 (art. 4) llama cañadas a las vías pecuarias cuya anchura no excede "
    "de 75 m. Es el máximo del tipo, no la anchura de esta vía: esa la fija su orden de "
    "clasificación."
)
TYPE_TEXT_CORDEL = (
    "Cordel: la Ley 3/1995 (art. 4) llama cordeles a las vías pecuarias cuya anchura no "
    "sobrepasa los 37,5 m. Es el máximo del tipo, no la anchura de esta vía: esa la fija su "
    "orden de clasificación."
)
TYPE_TEXT_VEREDA = (
    "Vereda: la Ley 3/1995 (art. 4) llama veredas a las vías pecuarias cuya anchura no es "
    "superior a 20 m. Es el máximo del tipo, no la anchura de esta vía: esa la fija su orden "
    "de clasificación."
)
TYPE_TEXT_COLADA = (
    "Colada: según la Ley 3/1995 (art. 4), la anchura de las coladas la determina el acto de "
    "clasificación; la ley no les fija un máximo."
)
TYPE_TEXT_COLADA_ABREVADERO = (
    "Colada con abrevadero: según la Ley 3/1995 (art. 4), la anchura de la colada y la "
    "superficie del abrevadero las determina el acto de clasificación."
)
TYPE_TEXT_ASSOCIATED_PLACE = (
    "Lugar asociado al tránsito ganadero (abrevadero o descansadero): según la Ley 3/1995 "
    "(art. 4), su superficie la determina el acto de clasificación."
)
TYPE_TEXT_NO_DATA = "Tipo de vía: sin dato."

PUBLISHED_TYPE_TEXTS: dict[str, str] = {
    "TYPE_TEXT_CANADA": TYPE_TEXT_CANADA,
    "TYPE_TEXT_CORDEL": TYPE_TEXT_CORDEL,
    "TYPE_TEXT_VEREDA": TYPE_TEXT_VEREDA,
    "TYPE_TEXT_COLADA": TYPE_TEXT_COLADA,
    "TYPE_TEXT_COLADA_ABREVADERO": TYPE_TEXT_COLADA_ABREVADERO,
    "TYPE_TEXT_ASSOCIATED_PLACE": TYPE_TEXT_ASSOCIATED_PLACE,
    "TYPE_TEXT_NO_DATA": TYPE_TEXT_NO_DATA,
}
"""Todas las plantillas públicas, por nombre de constante (todas entran en la huella)."""

PUBLISHED_TYPE_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 2),
    validation_url="https://github.com/murcialito/paso-comun/issues/522#issuecomment-7357413629",
    text_hash="36a710f78021a38485227152b4aa937e276bd6a063b5abb64a33f0e6c111f722",
)
"""Marca de aprobación del fundador de `PUBLISHED_TYPE_TEXTS` (los siete, tal cual)."""

_TEXT_KEY_BY_CLASS: Mapping[TypeTextClass, str] = MappingProxyType(
    {
        "canada": "TYPE_TEXT_CANADA",
        "cordel": "TYPE_TEXT_CORDEL",
        "vereda": "TYPE_TEXT_VEREDA",
        "colada": "TYPE_TEXT_COLADA",
        "colada_abrevadero": "TYPE_TEXT_COLADA_ABREVADERO",
        "lugar_asociado": "TYPE_TEXT_ASSOCIATED_PLACE",
        "sin_dato": "TYPE_TEXT_NO_DATA",
    }
)

TYPE_CLASS_BY_DS_TIPO: Mapping[str, TypeTextClass] = MappingProxyType(
    {
        "Cañada": "canada",
        "Cordel": "cordel",
        "Vereda": "vereda",
        "Colada": "colada",
        "Colada-Abrevadero": "colada_abrevadero",
        "Abrevadero": "lugar_asociado",
        "Descansadero": "lugar_asociado",
        "Descansadero-Abrevadero": "lugar_asociado",
        "Abrevadero-Descansadero": "lugar_asociado",
    }
)
"""Clase de cada `DS_TIPO` de `LIVESTOCK_TRAIL_TYPE_ROLE` (un test exige las mismas claves)."""

LAW_FIGURE_CLASSES: Mapping[TypeTextClass, str] = MappingProxyType(
    {"canada": "Cañada", "cordel": "Cordel", "vereda": "Vereda"}
)
"""Clases cuyo texto lleva la cifra de la ley; valor = clave de `LAW_PHRASES`."""

_METRES_IN_TEXT_RE = re.compile(r"\b([0-9]+(?:,[0-9]+)?) m\b")
_METRES_IN_LAW_RE = re.compile(r"\b([0-9]+(?:,[0-9]+)?) metros\b")

assert set(TYPE_CLASS_BY_DS_TIPO) == set(LIVESTOCK_TRAIL_TYPE_ROLE)
assert set(_TEXT_KEY_BY_CLASS) == set(TYPE_TEXT_CLASSES)


class PublishedTypeTextError(ValueError):
    """La divulgación del tipo no se puede publicar. `reason` nombra el campo y el motivo,
    nunca el valor rechazado."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def published_type_text_fingerprint() -> str:
    """Texto canónico de las plantillas: líneas `CLAVE|plantilla` ordenadas por clave."""
    return "\n".join(f"{key}|{PUBLISHED_TYPE_TEXTS[key]}" for key in sorted(PUBLISHED_TYPE_TEXTS))


def compute_published_type_text_hash() -> str:
    return hashlib.sha256(published_type_text_fingerprint().encode("utf-8")).hexdigest()


def check_published_type_texts(
    validation: TextValidation | None = PUBLISHED_TYPE_TEXT_VALIDATION,
) -> None:
    """`PublishedTypeTextError` si no hay marca o su huella no es la de los textos."""
    if validation is None:
        raise PublishedTypeTextError("textos del tipo de vía sin marca de validación")
    if validation.text_hash != compute_published_type_text_hash():
        raise PublishedTypeTextError(
            "textos del tipo de vía distintos de los aprobados: pide un visto bueno nuevo"
        )


def render_type_text(text_class: TypeTextClass) -> str:
    """Única fuente del texto publicado de una clase."""
    if text_class not in _TEXT_KEY_BY_CLASS:
        raise PublishedTypeTextError("clase de tipo no reconocida")
    return PUBLISHED_TYPE_TEXTS[_TEXT_KEY_BY_CLASS[text_class]]


def public_text_problem(text: str) -> str | None:
    """Motivo por el que un texto no puede salir publicado, o `None`: titularidad, palabras
    vetadas, referencias o localizadores de parcela. El motivo no repite el texto."""
    folded = text.casefold()
    if banned_words_in(text) or any(term in folded for term in OWNERSHIP_TERMS):
        return "texto con una palabra vetada"
    if CADASTRAL_REFERENCE_RE.search(text) or PARCEL_LOCATOR_RE.search(text):
        return "texto con algo con forma de referencia o localizador de parcela"
    return None


# --- Entidades -----------------------------------------------------------------------------
@dataclass(frozen=True)
class PublishedTypeSource:
    """Fuente publicada del texto: la cita `ley-3-1995-art-04` del catálogo normativo."""

    norm: str
    article: str
    url: str

    def __post_init__(self) -> None:
        for field, value in (("norma", self.norm), ("articulo", self.article)):
            if not isinstance(value, str) or not value.strip():
                raise PublishedTypeTextError(f"fuente: {field} debe ser texto no vacío")
        if not isinstance(self.url, str) or not self.url.startswith(BOE_CONSOLIDATED_URL_PREFIX):
            raise PublishedTypeTextError("fuente: url no es un texto consolidado del BOE")

    @classmethod
    def from_citation(cls, citation: NormativeCitation) -> "PublishedTypeSource":
        return cls(norm=citation.norm_title, article=citation.article, url=citation.url)


@dataclass(frozen=True)
class PublishedTypeText:
    """Divulgación del tipo de una vía: `DS_TIPO` normalizado (None en `sin_dato`), clase,
    texto aprobado y fuente (None solo en `sin_dato`)."""

    trail_type: str | None
    text_class: TypeTextClass
    text: str
    source: PublishedTypeSource | None

    def __post_init__(self) -> None:
        if self.text_class not in TYPE_TEXT_CLASSES:
            raise PublishedTypeTextError("clase de tipo no reconocida")
        no_data = self.text_class == "sin_dato"
        if no_data != (self.trail_type is None) or no_data != (self.source is None):
            raise PublishedTypeTextError("sin_dato va sin tipo ni fuente, y solo sin_dato")
        if not no_data:
            if TYPE_CLASS_BY_DS_TIPO.get(self.trail_type or "") != self.text_class:
                raise PublishedTypeTextError("tipo distinto del de su clase")
            if not isinstance(self.source, PublishedTypeSource):
                raise PublishedTypeTextError("fuente no válida")
        if self.text != render_type_text(self.text_class):
            raise PublishedTypeTextError("texto distinto del aprobado para su clase")
        problem = public_text_problem(self.text)
        if problem is not None:
            raise PublishedTypeTextError(problem)


NO_TYPE_TEXT = PublishedTypeText(None, "sin_dato", TYPE_TEXT_NO_DATA, None)
"""«Tipo de vía: sin dato.»: tipo ausente, vacío o desconocido."""


def normalize_trail_type(trail_type: str | None) -> str | None:
    """NFC y sin espacios en los extremos; None si es ausente o vacío."""
    if not isinstance(trail_type, str):
        return None
    normalized = unicodedata.normalize("NFC", trail_type).strip()
    return normalized or None


def published_type_text(trail_type: str | None, source: PublishedTypeSource) -> PublishedTypeText:
    """Ausente, vacío o fuera de `TYPE_CLASS_BY_DS_TIPO` → `NO_TYPE_TEXT` (no falla, no infiere);
    si no, el texto aprobado de su clase con la fuente."""
    normalized = normalize_trail_type(trail_type)
    if normalized is None or normalized not in TYPE_CLASS_BY_DS_TIPO:
        return NO_TYPE_TEXT
    text_class = TYPE_CLASS_BY_DS_TIPO[normalized]
    return PublishedTypeText(normalized, text_class, render_type_text(text_class), source)


def type_text_citation(catalog: NormativeCatalog) -> NormativeCitation:
    """La cita `TYPE_TEXT_CITATION_ID` del catálogo; `PublishedTypeTextError` si falta."""
    for citation in catalog.citations:
        if citation.citation_id == TYPE_TEXT_CITATION_ID:
            return citation
    raise PublishedTypeTextError(
        f"cita {TYPE_TEXT_CITATION_ID}: no está en el catálogo normativo"
    )


def check_type_text_citation(catalog: NormativeCatalog) -> PublishedTypeSource:
    """Comprueba que cada línea de `LAW_PHRASES` de `LAW_FIGURE_CLASSES` está ENTERA en el
    texto de la cita y que la cifra en metros del texto aprobado de la clase es la de esa línea.
    Devuelve la fuente publicada."""
    citation = type_text_citation(catalog)
    where = f"cita {TYPE_TEXT_CITATION_ID}"
    lines = citation.text.split("\n")
    for text_class, ds_tipo in LAW_FIGURE_CLASSES.items():
        phrase = LAW_PHRASES[ds_tipo]
        if phrase not in lines:
            raise PublishedTypeTextError(
                f"{where}: no trae como línea completa la frase del tipo {ds_tipo}"
            )
        law_figures = _METRES_IN_LAW_RE.findall(phrase)
        text_figures = _METRES_IN_TEXT_RE.findall(render_type_text(text_class))
        if len(law_figures) != 1 or text_figures != law_figures:
            raise PublishedTypeTextError(
                f"{where}: la cifra del texto del tipo {ds_tipo} no es la de la ley"
            )
    try:
        return PublishedTypeSource.from_citation(citation)
    except PublishedTypeTextError as error:
        raise PublishedTypeTextError(f"{where}: {error.reason}") from error

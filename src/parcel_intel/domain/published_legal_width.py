"""Anchura legal publicada de las vías pecuarias — historia #469, ADR 0093.

Lleva al visor la anchura legal curada de las órdenes de clasificación del BOE (#283,
ADR 0073) como campo `anchura_legal` de cada vía de `site/datos/vias.json` (#404, ADR 0083).

- Asociación: la de ADR 0073 (`match_idem_section`), por nombre normalizado y tramo
  exactos, con el `CD_MUNI` del tramo de la IDEM. Sin orden, sin casar, anejo o fuera del
  ámbito: «Anchura legal: sin dato.». Nunca el máximo del art. 4 ni una cifra inferida.
- Resultados cerrados (`PUBLISHED_WIDTH_OUTCOMES`): `con_cifra`, `variable_con_minimo`,
  `sin_anchura_en_orden`, `ambigua` (todas las candidatas, sin elegir) y `sin_dato`.
- Textos públicos aprobados por el fundador el 2026-12-01 en #469
  (`PUBLISHED_LEGAL_WIDTH_TEXT_VALIDATION`). `render_published_legal_width` es la única
  fuente del texto; cambiar una plantilla cambia la huella y exige un visto bueno nuevo.
- Solo datos de cita de cada orden (identificador, tipo, fecha, boletín, URLs, fecha de
  descarga, licencia y atribución del BOE); nunca el texto de la orden.

Solo stdlib y `domain`. Ningún motivo de error repite un valor del fichero curado.
"""

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal, get_args

from parcel_intel.domain.legal_width import (
    BOE_ATTRIBUTION,
    BOE_IDENTIFIER_RE,
    BOE_PDF_URL_RE,
    BOE_REUSE_LICENSE,
    BOE_SOURCE,
    ORDER_KINDS,
    ClassificationOrder,
    InvalidLegalWidthError,
    LegalWidth,
    LegalWidthCatalog,
    LegalWidthMatch,
    LegalWidthStatus,
    OrderKind,
    boe_record_url,
    format_metres,
    unit_legal_width,
)
from parcel_intel.domain.ownership_terms import OWNERSHIP_TERMS
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.public_card import TextValidation, banned_words_in
from parcel_intel.domain.public_dates import public_day

PublishedWidthOutcome = Literal[
    "con_cifra", "variable_con_minimo", "sin_anchura_en_orden", "ambigua", "sin_dato"
]
PUBLISHED_WIDTH_OUTCOMES: tuple[PublishedWidthOutcome, ...] = get_args(PublishedWidthOutcome)
PUBLISHED_LEGAL_WIDTH_METHOD = "anchura_legal_por_tramo_idem@1"
MAX_PUBLISHED_WIDTH_VALUES = 6

# --- Textos públicos (aprobados por el fundador en #469) ----------------------------------
LEGAL_WIDTH_FIGURE = (
    "Anchura legal: {n} m ({cita}). Es la anchura que fija la orden; la franja dibujada es "
    "la de la IDEM y no es un deslinde."
)
LEGAL_WIDTH_SURVEY = "La orden remite el deslinde; la anchura efectiva puede variar."
LEGAL_WIDTH_AMBIGUOUS = (
    "La orden da más de una anchura que puede corresponder a esta vía; se citan todas, sin "
    "elegir ninguna."
)
LEGAL_WIDTH_NO_DATA = "Anchura legal: sin dato."
LEGAL_WIDTH_CITATION_SECTION = "Tramo {k} de la {orden}"
LEGAL_WIDTH_CITATION_SINGLE = "{orden}"
LEGAL_WIDTH_ORDER_CLASSIFICATION = "orden de clasificación de {fecha}, {boletin}"
LEGAL_WIDTH_ORDER_MODIFICATION = "orden de modificación de la clasificación de {fecha}, {boletin}"
LEGAL_WIDTH_NOT_IN_ORDER = "Anchura legal: la orden no da anchura para este tramo ({cita})."
LEGAL_WIDTH_VARIABLE = (
    "Anchura legal: variable, con un mínimo de {n} m ({cita}). La determina el deslinde; la "
    "franja dibujada es la de la IDEM y no es un deslinde."
)
LEGAL_WIDTH_AMBIGUOUS_ITEM = "{n} m ({cita})"
LEGAL_WIDTH_AMBIGUOUS_ITEM_MINIMUM = "mínimo {n} m ({cita})"
LEGAL_WIDTH_AMBIGUOUS_ITEM_NO_FIGURE = "sin anchura ({cita})"
LEGAL_WIDTH_AMBIGUOUS_SEPARATOR = "; "

PUBLISHED_LEGAL_WIDTH_TEXTS: dict[str, str] = {
    "LEGAL_WIDTH_FIGURE": LEGAL_WIDTH_FIGURE,
    "LEGAL_WIDTH_SURVEY": LEGAL_WIDTH_SURVEY,
    "LEGAL_WIDTH_AMBIGUOUS": LEGAL_WIDTH_AMBIGUOUS,
    "LEGAL_WIDTH_NO_DATA": LEGAL_WIDTH_NO_DATA,
    "LEGAL_WIDTH_CITATION_SECTION": LEGAL_WIDTH_CITATION_SECTION,
    "LEGAL_WIDTH_CITATION_SINGLE": LEGAL_WIDTH_CITATION_SINGLE,
    "LEGAL_WIDTH_ORDER_CLASSIFICATION": LEGAL_WIDTH_ORDER_CLASSIFICATION,
    "LEGAL_WIDTH_ORDER_MODIFICATION": LEGAL_WIDTH_ORDER_MODIFICATION,
    "LEGAL_WIDTH_NOT_IN_ORDER": LEGAL_WIDTH_NOT_IN_ORDER,
    "LEGAL_WIDTH_VARIABLE": LEGAL_WIDTH_VARIABLE,
    "LEGAL_WIDTH_AMBIGUOUS_ITEM": LEGAL_WIDTH_AMBIGUOUS_ITEM,
    "LEGAL_WIDTH_AMBIGUOUS_ITEM_MINIMUM": LEGAL_WIDTH_AMBIGUOUS_ITEM_MINIMUM,
    "LEGAL_WIDTH_AMBIGUOUS_ITEM_NO_FIGURE": LEGAL_WIDTH_AMBIGUOUS_ITEM_NO_FIGURE,
    "LEGAL_WIDTH_AMBIGUOUS_SEPARATOR": LEGAL_WIDTH_AMBIGUOUS_SEPARATOR,
}
"""Todas las plantillas públicas, por nombre de constante (todas entran en la huella)."""

PUBLISHED_LEGAL_WIDTH_TEXT_VALIDATION = TextValidation(
    validated_by_founder=date(2026, 12, 1),
    validation_url="https://github.com/murcialito/paso-comun/issues/469#issuecomment-7321275154",
    text_hash="d613a4a83214ef6aa809ad76c3925386c3aa449370b6895f2afeec65087a0f96",
)
"""Marca de aprobación del fundador de `PUBLISHED_LEGAL_WIDTH_TEXTS` (los cuatro textos base
se aprobaron el mismo día en
https://github.com/murcialito/paso-comun/issues/469#issuecomment-7306821640)."""

_ORDER_TEMPLATES: dict[OrderKind, str] = {
    "clasificacion": LEGAL_WIDTH_ORDER_CLASSIFICATION,
    "modificacion": LEGAL_WIDTH_ORDER_MODIFICATION,
}
_OUTCOME_BY_STATUS: dict[LegalWidthStatus, PublishedWidthOutcome] = {
    "fijada_en_orden": "con_cifra",
    "pendiente_de_deslinde": "con_cifra",
    "variable_con_minimo": "variable_con_minimo",
    "sin_anchura_en_orden": "sin_anchura_en_orden",
}
_FORMULA_RE = re.compile(r"miteco|aproximativ", re.IGNORECASE)
REASON_ANNULLED_NOT_PUBLISHABLE = (
    "anchura clasificacion_anulada: no hay texto público aprobado; pide el texto al fundador"
)
"""Motivo fijo (#794, ADR 0139): una anchura anulada por sentencia no se publica hasta que
el fundador apruebe su texto; nunca sale con la cifra anulada ni como otro resultado."""


class PublishedLegalWidthError(ValueError):
    """La anchura legal no se puede publicar. `reason` nombra el campo y el motivo, nunca
    el valor rechazado."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def published_legal_width_text_fingerprint() -> str:
    """Texto canónico de las plantillas: líneas `CLAVE|plantilla` ordenadas por clave."""
    return "\n".join(
        f"{key}|{PUBLISHED_LEGAL_WIDTH_TEXTS[key]}" for key in sorted(PUBLISHED_LEGAL_WIDTH_TEXTS)
    )


def compute_published_legal_width_text_hash() -> str:
    return hashlib.sha256(published_legal_width_text_fingerprint().encode("utf-8")).hexdigest()


def check_published_legal_width_texts(
    validation: TextValidation | None = PUBLISHED_LEGAL_WIDTH_TEXT_VALIDATION,
) -> None:
    """`PublishedLegalWidthError` si no hay marca o su huella no es la de los textos."""
    if validation is None:
        raise PublishedLegalWidthError("textos de la anchura legal sin marca de validación")
    if validation.text_hash != compute_published_legal_width_text_hash():
        raise PublishedLegalWidthError(
            "textos de la anchura legal distintos de los aprobados: pide un visto bueno nuevo"
        )


# --- Entidades -----------------------------------------------------------------------------
@dataclass(frozen=True)
class PublishedOrderCitation:
    """Datos de cita de una orden del BOE; nunca su texto."""

    identifier: str
    kind: OrderKind
    order_date: date
    bulletin: str
    record_url: str
    pdf_url: str
    retrieved_at: date
    license: str
    attribution: str

    def __post_init__(self) -> None:
        if not isinstance(self.identifier, str) or not BOE_IDENTIFIER_RE.fullmatch(self.identifier):
            raise PublishedLegalWidthError("orden: identificador sin la forma del BOE")
        if self.kind not in ORDER_KINDS:
            raise PublishedLegalWidthError("orden: tipo no reconocido")
        if self.bulletin != BOE_SOURCE:
            raise PublishedLegalWidthError("orden: boletín distinto del BOE")
        if self.record_url != boe_record_url(self.identifier):
            raise PublishedLegalWidthError("orden: url no es la ficha del BOE de la orden")
        if not isinstance(self.pdf_url, str) or not BOE_PDF_URL_RE.fullmatch(self.pdf_url):
            raise PublishedLegalWidthError("orden: url_pdf no es un PDF de la sede del BOE")
        if self.license != BOE_REUSE_LICENSE:
            raise PublishedLegalWidthError("orden: licencia distinta de la del BOE")
        if self.attribution != BOE_ATTRIBUTION:
            raise PublishedLegalWidthError("orden: atribución distinta de la del BOE")
        if self.retrieved_at < self.order_date:
            raise PublishedLegalWidthError("orden: fecha de descarga anterior a la de la orden")

    @classmethod
    def from_order(cls, order: ClassificationOrder) -> "PublishedOrderCitation":
        return cls(
            identifier=order.identifier,
            kind=order.kind,
            order_date=order.order_date,
            bulletin=order.provenance.source,
            record_url=order.record_url,
            pdf_url=order.pdf_url,
            retrieved_at=order.provenance.retrieved_at,
            license=str(order.provenance.license),
            attribution=order.attribution,
        )


@dataclass(frozen=True)
class PublishedWidthValue:
    """Una anchura de la orden con su cita. `section` es el tramo de la orden, o None si la
    vía curada tiene una sola anchura."""

    section: int | None
    status: LegalWidthStatus
    metres: float | None
    minimum_m: float | None
    order: PublishedOrderCitation

    def __post_init__(self) -> None:
        if self.section is not None and (
            isinstance(self.section, bool) or not isinstance(self.section, int) or self.section < 1
        ):
            raise PublishedLegalWidthError("tramo_orden debe ser un entero desde 1 o nulo")
        if self.status == "clasificacion_anulada":
            raise PublishedLegalWidthError(REASON_ANNULLED_NOT_PUBLISHABLE)
        try:
            LegalWidth(self.section or 1, self.status, self.metres, self.minimum_m)
        except InvalidLegalWidthError as error:
            raise PublishedLegalWidthError(f"anchura: {error}") from error
        if not isinstance(self.order, PublishedOrderCitation):
            raise PublishedLegalWidthError("anchura: orden sin cita")

    def sort_key(self) -> tuple[str, int]:
        return (self.order.identifier, self.section or 0)

    @classmethod
    def from_width(
        cls, width: LegalWidth, section: int | None, order: ClassificationOrder
    ) -> "PublishedWidthValue":
        return cls(
            section=section,
            status=width.status,
            metres=width.metres,
            minimum_m=width.minimum_m,
            order=PublishedOrderCitation.from_order(order),
        )


def _citation(value: PublishedWidthValue) -> str:
    order = _ORDER_TEMPLATES[value.order.kind].format(
        fecha=public_day(value.order.order_date), boletin=value.order.bulletin
    )
    if value.section is None:
        return LEGAL_WIDTH_CITATION_SINGLE.format(orden=order)
    return LEGAL_WIDTH_CITATION_SECTION.format(k=value.section, orden=order)


def _ambiguous_item(value: PublishedWidthValue) -> str:
    cita = _citation(value)
    if value.metres is not None:
        return LEGAL_WIDTH_AMBIGUOUS_ITEM.format(n=format_metres(value.metres), cita=cita)
    if value.minimum_m is not None:
        return LEGAL_WIDTH_AMBIGUOUS_ITEM_MINIMUM.format(
            n=format_metres(value.minimum_m), cita=cita
        )
    return LEGAL_WIDTH_AMBIGUOUS_ITEM_NO_FIGURE.format(cita=cita)


def render_published_legal_width(
    outcome: PublishedWidthOutcome, values: Sequence[PublishedWidthValue]
) -> str:
    """Única fuente del texto publicado. `PublishedLegalWidthError` si los valores no
    corresponden al resultado."""
    if outcome == "sin_dato":
        if values:
            raise PublishedLegalWidthError("sin_dato no lleva anchuras")
        return LEGAL_WIDTH_NO_DATA
    if outcome == "ambigua":
        if not 2 <= len(values) <= MAX_PUBLISHED_WIDTH_VALUES:
            raise PublishedLegalWidthError(
                f"ambigua lleva de 2 a {MAX_PUBLISHED_WIDTH_VALUES} anchuras"
            )
        items = LEGAL_WIDTH_AMBIGUOUS_SEPARATOR.join(_ambiguous_item(v) for v in values)
        return f"{LEGAL_WIDTH_AMBIGUOUS} {items}."
    if outcome not in PUBLISHED_WIDTH_OUTCOMES:
        raise PublishedLegalWidthError("resultado no reconocido")
    if len(values) != 1:
        raise PublishedLegalWidthError(f"{outcome} lleva exactamente una anchura")
    [value] = values
    if _OUTCOME_BY_STATUS[value.status] != outcome:
        raise PublishedLegalWidthError("estado de la anchura distinto del resultado")
    cita = _citation(value)
    if outcome == "con_cifra":
        assert value.metres is not None
        text = LEGAL_WIDTH_FIGURE.format(n=format_metres(value.metres), cita=cita)
        if value.status == "pendiente_de_deslinde":
            text = f"{text} {LEGAL_WIDTH_SURVEY}"
        return text
    if outcome == "variable_con_minimo":
        assert value.minimum_m is not None
        return LEGAL_WIDTH_VARIABLE.format(n=format_metres(value.minimum_m), cita=cita)
    return LEGAL_WIDTH_NOT_IN_ORDER.format(cita=cita)


def _check_public_text(text: str) -> None:
    """Última barrera del texto: nada de titularidad, referencias, localizadores, palabras
    vetadas ni la fórmula excluida por el fundador."""
    folded = text.casefold()
    if banned_words_in(text) or any(term in folded for term in OWNERSHIP_TERMS):
        raise PublishedLegalWidthError("texto con una palabra vetada")
    if CADASTRAL_REFERENCE_RE.search(text) or PARCEL_LOCATOR_RE.search(text):
        raise PublishedLegalWidthError(
            "texto con algo con forma de referencia o localizador de parcela"
        )
    if _FORMULA_RE.search(text):
        raise PublishedLegalWidthError("texto con una fuente no admitida")


@dataclass(frozen=True)
class PublishedLegalWidth:
    """Anchura legal publicada de una vía: resultado, texto aprobado y sus anchuras."""

    outcome: PublishedWidthOutcome
    text: str
    values: tuple[PublishedWidthValue, ...]

    def __post_init__(self) -> None:
        if self.outcome not in PUBLISHED_WIDTH_OUTCOMES:
            raise PublishedLegalWidthError("resultado no reconocido")
        if not isinstance(self.values, tuple):
            raise PublishedLegalWidthError("anchuras debe ser una tupla")
        if self.outcome == "ambigua":
            keys = [value.sort_key() for value in self.values]
            if keys != sorted(keys) or len(set(keys)) != len(keys):
                raise PublishedLegalWidthError(
                    "las anchuras de una ambigua van ordenadas y sin repetir"
                )
        if self.text != render_published_legal_width(self.outcome, self.values):
            raise PublishedLegalWidthError("texto distinto del aprobado para su resultado")
        _check_public_text(self.text)


NO_LEGAL_WIDTH = PublishedLegalWidth(outcome="sin_dato", text=LEGAL_WIDTH_NO_DATA, values=())
"""«Anchura legal: sin dato.»: sin orden, sin casar, anejo o fuera del ámbito."""


def _build(
    outcome: PublishedWidthOutcome, values: Sequence[PublishedWidthValue]
) -> PublishedLegalWidth:
    ordered = tuple(values)
    return PublishedLegalWidth(
        outcome=outcome, text=render_published_legal_width(outcome, ordered), values=ordered
    )


def published_legal_width(
    match: LegalWidthMatch, catalog: LegalWidthCatalog | None
) -> PublishedLegalWidth:
    """casada → `con_cifra` (fijada_en_orden, pendiente_de_deslinde), `variable_con_minimo`
    o `sin_anchura_en_orden` con su único valor; ambigua → los valores de `unit_legal_width`
    de cada candidata (más de `MAX_PUBLISHED_WIDTH_VALUES` → `PublishedLegalWidthError`);
    sin_casar → `NO_LEGAL_WIDTH`."""
    if match.outcome == "sin_casar":
        return NO_LEGAL_WIDTH
    if match.outcome == "casada":
        if match.width is None or match.order is None or match.unit is None:
            raise PublishedLegalWidthError("una casada sin anchura, orden o unidad")
        value = PublishedWidthValue.from_width(match.width, match.unit.section, match.order)
        return _build(_OUTCOME_BY_STATUS[value.status], (value,))
    if match.outcome != "ambigua":
        raise PublishedLegalWidthError("resultado de asociación no reconocido")
    if catalog is None:
        raise PublishedLegalWidthError("una ambigua sin catálogo")
    if len(match.candidates) > MAX_PUBLISHED_WIDTH_VALUES:
        raise PublishedLegalWidthError(
            f"más de {MAX_PUBLISHED_WIDTH_VALUES} anchuras candidatas para una vía"
        )
    values: list[PublishedWidthValue] = []
    for unit in match.candidates:
        width, order = unit_legal_width(catalog, unit)
        values.append(PublishedWidthValue.from_width(width, unit.section, order))
    values.sort(key=PublishedWidthValue.sort_key)
    return _build("ambigua", values)

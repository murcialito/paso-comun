"""Anchura oficial citada en la ficha de inventario (historia #290, ADR 0085).

Para cada vía pecuaria con la que el tramo **coincide** (`LivestockTrailMatch` de #292,
nunca un enlace en un extremo) se cita una sola fuente, por este orden de preferencia:

1. la anchura de la orden de clasificación curada en #283 (ADR 0073), asociada con
   `match_idem_section` por nombre normalizado y tramo EXACTOS, y redactada solo por
   `describe_legal_width` (siempre con su estado y su orden);
2. si no, el máximo por tipo del art. 4 de la Ley 3/1995 (`Cañada`, `Cordel`, `Vereda`),
   citando la línea literal del catálogo normativo (`LAW_CITATION_ID`); ninguna constante
   de este módulo lleva la cifra de la ley: solo se busca la línea entera en el texto;
3. si no, «sin dato en las fuentes consultadas» (coladas y anejos sin orden).

Pertenencia al municipio: el `id` publicado de una vía es su `CD_VP` y su prefijo es el
`CD_MUNI` (patrón comprobado en las fixtures de la IDEM). Un elemento de otro término, sin
`CD_VP` válido, sin nombre o sin tipo nunca se asocia con la orden del municipio.

El sistema cita; no compara la anchura de la orden con la de la ley ni con la capa, ni
dice si la franja la respeta. Solo stdlib. Los mensajes de error nombran campo y motivo,
nunca el valor (lección de #168).
"""

import hashlib
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType

from parcel_intel.domain.dossier_inventory import (
    MAX_INVENTORY_WIDTH_VALUES,
    InventoryWidth,
    InventoryWidthEntry,
    InventoryWidthValue,
)
from parcel_intel.domain.dossier_validation import InvalidDossierError
from parcel_intel.domain.inventory_connections import LivestockTrailMatch, MatchedLivestockElement
from parcel_intel.domain.legal_width import (
    ClassificationOrder,
    LegalWidth,
    LegalWidthCatalog,
    describe_legal_width,
    match_idem_section,
    unit_legal_width,
)
from parcel_intel.domain.livestock_trail import (
    LIVESTOCK_TRAIL_TYPE_ROLE,
    UnknownLivestockTrailTypeError,
)
from parcel_intel.domain.normative_citation import (
    NormativeCatalog,
    NormativeCitation,
    citation_attribution,
)
from parcel_intel.domain.public_card import TextValidation

LAW_CITATION_ID = "ley-3-1995-art-04"
LAW_PHRASES: Mapping[str, str] = MappingProxyType(
    {
        "Cañada": "a) Las cañadas son aquellas vías cuya anchura no exceda de los 75 metros.",
        "Cordel": "b) Son cordeles, cuando su anchura no sobrepase los 37,5 metros.",
        "Vereda": "c) Veredas son las vías que tienen una anchura no superior a los 20 metros.",
    }
)
"""Claves = `DS_TIPO`; valores = líneas COMPLETAS del texto de la cita `LAW_CITATION_ID`.
No es la fuente de la cifra: se comprueba que la línea esté tal cual en el catálogo, y lo
que sale en la ficha es la línea del catálogo (CA17)."""

_CD_VP_RE = re.compile(r"[0-9]{5}[0-9A-Z]{2}(?:,[0-9]+)?")
_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")

# --- Textos fijos (propuestos por el arquitecto; visto bueno del fundador, 2026-11-30) -----
WIDTH_TRAIL = "Vía pecuaria «{nombre}» ({tipo})"
WIDTH_TRAIL_NO_TYPE = "Vía pecuaria «{nombre}»"
WIDTH_TRAIL_UNNAMED = "Una vía pecuaria ({tipo})"
WIDTH_TRAIL_UNNAMED_NO_TYPE = "Una vía pecuaria"
WIDTH_ORDER_SECTION = "Tramo {n} de la orden: {anchura}"
WIDTH_ORDER_SEVERAL = (
    "La orden da más de una anchura que puede corresponder a esta vía; se citan todas, "
    "sin elegir ninguna."
)
WIDTH_LAW = (
    "Máximo que fija la Ley 3/1995, de Vías Pecuarias (art. 4), para este tipo de vía; no es "
    "la anchura de este tramo."
)
WIDTH_ORDER_RECORD = "Orden {identificador}, de {fecha}: {url}"
WIDTH_ORDER_PDF = "Texto de la orden (PDF): {url}"
WIDTH_LAW_RECORD = "{norma}, {articulo}: {url}"
WIDTH_RETRIEVED = (
    "Consultado el {fecha}; última actualización del texto consolidado: {actualizacion}"
)

OFFICIAL_WIDTH_TEXTS: dict[str, str] = {
    "WIDTH_TRAIL": WIDTH_TRAIL,
    "WIDTH_TRAIL_NO_TYPE": WIDTH_TRAIL_NO_TYPE,
    "WIDTH_TRAIL_UNNAMED": WIDTH_TRAIL_UNNAMED,
    "WIDTH_TRAIL_UNNAMED_NO_TYPE": WIDTH_TRAIL_UNNAMED_NO_TYPE,
    "WIDTH_ORDER_SECTION": WIDTH_ORDER_SECTION,
    "WIDTH_ORDER_SEVERAL": WIDTH_ORDER_SEVERAL,
    "WIDTH_LAW": WIDTH_LAW,
    "WIDTH_ORDER_RECORD": WIDTH_ORDER_RECORD,
    "WIDTH_ORDER_PDF": WIDTH_ORDER_PDF,
    "WIDTH_LAW_RECORD": WIDTH_LAW_RECORD,
    "WIDTH_RETRIEVED": WIDTH_RETRIEVED,
}
"""Todos los textos fijos de la anchura oficial, por nombre de constante. Huella propia:
no entran en `INVENTORY_TEXTS` (cambiaría la huella aprobada de #289)."""

OFFICIAL_WIDTH_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 11, 30),
    validation_url="https://github.com/murcialito/paso-comun/pull/382#issuecomment-7279646984",
    text_hash="549086ab7606f55692148104fa60f86b840fbdb7453f358a2f82e51f69664c47",
)
"""Marca de aprobación del fundador de `OFFICIAL_WIDTH_TEXTS` (fecha, URL de su comentario
y huella de `compute_official_width_text_hash()`). Sin ella, el caso de uso no produce
ninguna anchura (CA11)."""


def official_width_text_fingerprint() -> str:
    """Texto canónico de los textos fijos: líneas `CLAVE|texto` ordenadas por clave."""
    return "\n".join(f"{key}|{OFFICIAL_WIDTH_TEXTS[key]}" for key in sorted(OFFICIAL_WIDTH_TEXTS))


def compute_official_width_text_hash() -> str:
    return hashlib.sha256(official_width_text_fingerprint().encode("utf-8")).hexdigest()


def official_width_texts_approved() -> bool:
    """La marca existe y su huella es la de los textos actuales."""
    return (
        OFFICIAL_WIDTH_TEXT_VALIDATION is not None
        and OFFICIAL_WIDTH_TEXT_VALIDATION.text_hash == compute_official_width_text_hash()
    )


class OfficialWidthError(ValueError):
    """No se puede calcular la anchura oficial. `field` y `reason`; nunca el valor."""

    def __init__(self, field: str, reason: str) -> None:
        super().__init__(f"anchura oficial: {field}: {reason}")
        self.field = field
        self.reason = reason


@dataclass(frozen=True)
class OfficialWidthResult:
    width: InventoryWidth | None
    names_withheld: int = 0
    """Nombres de vía que no pasaron `InventoryWidthEntry` y salen como «una vía pecuaria»."""


# --- Cálculo -----------------------------------------------------------------------------
def _format_date(value: date) -> str:
    return f"{value.day:02d}/{value.month:02d}/{value.year:04d}"


def _normalized_type(trail_type: str | None) -> str | None:
    if trail_type is None:
        return None
    return unicodedata.normalize("NFC", trail_type.strip()) or None


def is_own_element(municipality_code: str, element: MatchedLivestockElement) -> bool:
    """El elemento se puede asociar con la orden del municipio: `CD_VP` válido de ese
    municipio (prefijo = INE), con nombre y tipo."""
    identifier = element.identifier
    return (
        identifier is not None
        and _CD_VP_RE.fullmatch(identifier) is not None
        and identifier[:5] == municipality_code
        and element.name is not None
        and element.trail_type is not None
    )


_OrderKey = tuple[str, int, str, float | None, float | None]


@dataclass(frozen=True)
class _OrderWidth:
    width: LegalWidth
    order: ClassificationOrder
    section: int | None  # tramo de la orden si la vía tiene anchuras por tramo

    def key(self) -> _OrderKey:
        return (
            self.order.identifier,
            self.section or 0,
            self.width.status,
            self.width.metres,
            self.width.minimum_m,
        )


def _order_widths(
    municipality_code: str, element: MatchedLivestockElement, catalog: LegalWidthCatalog
) -> tuple[list[_OrderWidth], bool, bool]:
    """(anchuras de orden con cifra del elemento, viene de un `ambigua`, alguna anchura es
    `clasificacion_anulada`). Una anulada no aporta valor de orden (ADR 0139)."""
    assert element.identifier is not None
    assert element.name is not None
    assert element.trail_type is not None
    try:
        match = match_idem_section(
            municipality_code, element.identifier, element.name, element.trail_type, catalog
        )
    except UnknownLivestockTrailTypeError as error:
        raise OfficialWidthError("vía pecuaria", "tipo de vía no reconocido") from error
    if match.outcome == "casada":
        assert match.unit is not None
        assert match.width is not None
        assert match.order is not None
        if match.width.status == "clasificacion_anulada":
            return [], False, True
        if match.width.status == "sin_anchura_en_orden":
            return [], False, False
        return [_OrderWidth(match.width, match.order, match.unit.section)], False, False
    if match.outcome == "ambigua":
        found: list[_OrderWidth] = []
        annulled = False
        for unit in match.candidates:
            width, order = unit_legal_width(catalog, unit)
            if width.status == "clasificacion_anulada":
                annulled = True
            elif width.status != "sin_anchura_en_orden":
                found.append(_OrderWidth(width, order, unit.section))
        return found, bool(found), annulled
    return [], False, False


def _order_value(item: _OrderWidth) -> InventoryWidthValue:
    described = describe_legal_width(item.width, item.order)
    text = (
        WIDTH_ORDER_SECTION.format(n=item.section, anchura=described)
        if item.section is not None
        else described
    )
    order = item.order
    license_ = order.provenance.license
    assert license_ is not None  # `ClassificationOrder` exige la licencia del BOE
    return InventoryWidthValue(
        source="orden",
        text=text,
        quote=None,
        attribution=(
            WIDTH_ORDER_RECORD.format(
                identificador=order.identifier,
                fecha=_format_date(order.order_date),
                url=order.record_url,
            ),
            WIDTH_ORDER_PDF.format(url=order.pdf_url),
            order.attribution,
            license_,
        ),
    )


def _law_citation(normative: NormativeCatalog) -> NormativeCitation | None:
    return next((c for c in normative.citations if c.citation_id == LAW_CITATION_ID), None)


def _law_value(trail_type: str, normative: NormativeCatalog) -> InventoryWidthValue:
    citation = _law_citation(normative)
    if citation is None:
        raise OfficialWidthError(f"cita {LAW_CITATION_ID}", "no está en el catálogo normativo")
    phrase = LAW_PHRASES[trail_type]
    lines = citation.text.split("\n")
    if phrase not in lines:
        raise OfficialWidthError(
            f"cita {LAW_CITATION_ID}", f"no trae como línea completa la frase del tipo {trail_type}"
        )
    attribution = citation_attribution(citation)
    return InventoryWidthValue(
        source="ley",
        text=WIDTH_LAW,
        quote=lines[lines.index(phrase)],  # la línea del catálogo, no la constante
        attribution=(
            WIDTH_LAW_RECORD.format(
                norma=citation.norm_title, articulo=citation.article, url=attribution.url
            ),
            WIDTH_RETRIEVED.format(
                fecha=_format_date(attribution.retrieved_at),
                actualizacion=_format_date(attribution.last_updated),
            ),
            attribution.source_notice,
            citation.license,
            attribution.informative_notice,
        ),
    )


def _common_type(elements: Sequence[MatchedLivestockElement]) -> str | None:
    """El tipo común del grupo si es uno solo y de la tabla cerrada de la IDEM."""
    types = {_normalized_type(element.trail_type) for element in elements}
    if len(types) != 1:
        return None
    [only] = types
    return only if only in LIVESTOCK_TRAIL_TYPE_ROLE else None


def _entry_values(
    municipality_code: str,
    match: LivestockTrailMatch,
    legal_widths: LegalWidthCatalog | None,
    normative: NormativeCatalog,
) -> tuple[tuple[InventoryWidthValue, ...], str | None]:
    """(valores de una sola fuente, nota). Orden > ley > sin dato.

    Un elemento propio con la clasificación anulada por sentencia (ADR 0139), sin otra
    anchura de orden, deja la entrada sin valores: no cae al máximo de la ley (#794 CA8)."""
    order_items: dict[_OrderKey, _OrderWidth] = {}
    several = False
    annulled = False
    if legal_widths is not None:
        for element in match.elements:
            if not is_own_element(municipality_code, element):
                continue
            found, from_ambiguous, element_annulled = _order_widths(
                municipality_code, element, legal_widths
            )
            several = several or from_ambiguous
            annulled = annulled or element_annulled
            for item in found:
                order_items.setdefault(item.key(), item)
    if order_items:
        ordered = sorted(
            order_items.values(), key=lambda item: (item.order.identifier, item.section or 0)
        )
        _check_count(len(ordered))
        return tuple(_order_value(item) for item in ordered), (
            WIDTH_ORDER_SEVERAL if several else None
        )
    if annulled:
        return (), None
    law_types = [
        trail_type
        for trail_type in LAW_PHRASES
        if any(_normalized_type(element.trail_type) == trail_type for element in match.elements)
    ]
    _check_count(len(law_types))
    return tuple(_law_value(trail_type, normative) for trail_type in law_types), None


def _check_count(n: int) -> None:
    if n > MAX_INVENTORY_WIDTH_VALUES:
        raise OfficialWidthError(
            "vía pecuaria", f"más de {MAX_INVENTORY_WIDTH_VALUES} anchuras; no se recortan"
        )


def build_official_width(
    municipality_code: str,
    matches: Sequence[LivestockTrailMatch],
    legal_widths: LegalWidthCatalog | None,
    normative: NormativeCatalog,
) -> OfficialWidthResult:
    """Una entrada por vía coincidente, en el orden de `matches`. `width` es `None` si no
    hay vías o ninguna tiene anchura. Lanza `OfficialWidthError` (más de 6 anchuras en una
    vía, cita ausente o sin la línea del tipo, tipo desconocido en un elemento propio de un
    municipio con orden, catálogo de otro municipio)."""
    if not isinstance(municipality_code, str) or not _MUNICIPALITY_RE.fullmatch(municipality_code):
        raise OfficialWidthError("municipio", "no es un código INE de 5 cifras")
    if legal_widths is not None and legal_widths.municipality_code != municipality_code:
        raise OfficialWidthError("anchura legal", "el catálogo es de otro municipio")
    entries: list[InventoryWidthEntry] = []
    withheld = 0
    for match in matches:
        try:
            values, note = _entry_values(municipality_code, match, legal_widths, normative)
        except InvalidDossierError as error:
            raise OfficialWidthError("vía pecuaria", error.reason) from error
        trail_type = _common_type(match.elements)
        try:
            entry = InventoryWidthEntry(
                trail_name=match.name, trail_type=trail_type, note=note, values=values
            )
        except InvalidDossierError:
            if match.name is None:
                raise
            withheld += 1
            entry = InventoryWidthEntry(
                trail_name=None, trail_type=trail_type, note=note, values=values
            )
        entries.append(entry)
    if not any(entry.values for entry in entries):
        return OfficialWidthResult(width=None, names_withheld=withheld)
    return OfficialWidthResult(
        width=InventoryWidth(entries=tuple(entries)), names_withheld=withheld
    )


__all__ = [
    "LAW_CITATION_ID",
    "LAW_PHRASES",
    "OFFICIAL_WIDTH_TEXTS",
    "OFFICIAL_WIDTH_TEXT_VALIDATION",
    "WIDTH_LAW",
    "WIDTH_LAW_RECORD",
    "WIDTH_ORDER_PDF",
    "WIDTH_ORDER_RECORD",
    "WIDTH_ORDER_SECTION",
    "WIDTH_ORDER_SEVERAL",
    "WIDTH_RETRIEVED",
    "WIDTH_TRAIL",
    "WIDTH_TRAIL_NO_TYPE",
    "WIDTH_TRAIL_UNNAMED",
    "WIDTH_TRAIL_UNNAMED_NO_TYPE",
    "OfficialWidthError",
    "OfficialWidthResult",
    "build_official_width",
    "compute_official_width_text_hash",
    "is_own_element",
    "official_width_text_fingerprint",
    "official_width_texts_approved",
]

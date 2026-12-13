"""Anchura legal de las vías pecuarias según su orden de clasificación — historia #283,
ADR 0073.

El dato es la transcripción humana de las órdenes del BOE leídas en #281, curada en git
(`curated/vias_pecuarias/<ine>/anchuras.json`). La anchura es dato de la orden: no prueba
ninguna ocupación ni que el camino exista hoy con esa anchura, y nunca se presenta sin su
estado (`describe_legal_width` es la única fuente de texto).

La asociación con los tramos de la IDEM es determinista y exacta: nombre normalizado y
número de tramo. Nunca se asocia por parecido ni con un LLM, y `CD_VP` no decide.
"""

import math
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal, get_args

from parcel_intel.domain.livestock_trail import LivestockTrail, livestock_trail_role
from parcel_intel.domain.provenance import Provenance, Redistribution

LegalWidthStatus = Literal[
    "fijada_en_orden",
    "pendiente_de_deslinde",
    "variable_con_minimo",
    "sin_anchura_en_orden",
    "clasificacion_anulada",
]
LivestockTrailClass = Literal["cañada", "cordel", "vereda", "colada"]
OrderKind = Literal["clasificacion", "modificacion", "cumplimiento_de_sentencia"]
AssociationOutcome = Literal["casada", "ambigua", "sin_casar"]

LEGAL_WIDTH_STATUSES: tuple[LegalWidthStatus, ...] = get_args(LegalWidthStatus)
LIVESTOCK_TRAIL_CLASSES: tuple[LivestockTrailClass, ...] = get_args(LivestockTrailClass)
ORDER_KINDS: tuple[OrderKind, ...] = get_args(OrderKind)
CLASSIFYING_ORDER_KINDS: frozenset[OrderKind] = frozenset({"clasificacion", "modificacion"})
"""Órdenes que clasifican: las únicas que pueden ser la `orden` de una vía. Una de
cumplimiento de sentencia solo anula (historia #794, ADR 0139)."""

BOE_SOURCE = "BOE"
BOE_REUSE_LICENSE = (
    "Condiciones de reutilización del BOE (licencia tipo, Resolución de 27 de junio de 2024)"
)
BOE_ATTRIBUTION = "Basado en datos de la Agencia Estatal Boletín Oficial del Estado"
REASON_NO_ORDER = "sin orden localizada en las fuentes consultadas"
REASON_ANEJO = "anejo: la orden da superficie, no anchura"
REASON_NO_MATCH = "ningún nombre y tramo de la orden coincide"
REASON_TRAMO_CONFLICT = "tramo distinto en el nombre y en CD_VP"

BOE_IDENTIFIER_RE = re.compile(r"BOE-A-\d{4}-\d+")
BOE_PDF_URL_RE = re.compile(r"https://www\.boe\.es/boe/dias/\d{4}/\d{2}/\d{2}/pdfs/A\d+-\d+\.pdf")
IDEM_TRAIL_CODE_RE = re.compile(r"[0-9]{5}[0-9A-Z]{2}")
_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_IDEM_SECTION_RE = re.compile(r"[\s.,;:]*\(?\s*tramo\s+(\d+)\s*[ºª°]?\s*\)?\s*$", re.IGNORECASE)
_TRAIL_CODE_SECTION_RE = re.compile(r",(\d+)$")
_EDGE_CHARACTERS = " .,;:()-«»\"'"
_WITH_FIGURE: frozenset[LegalWidthStatus] = frozenset({"fijada_en_orden", "pendiente_de_deslinde"})


class InvalidLegalWidthError(ValueError):
    """Una anchura, orden, vía o catálogo no cumple sus invariantes. El mensaje nombra
    el campo y nunca repite el valor rechazado."""


def boe_record_url(identifier: str) -> str:
    """URL de la ficha del BOE de una disposición."""
    return f"https://www.boe.es/buscar/doc.php?id={identifier}"


def _check_municipality(code: object) -> None:
    if not isinstance(code, str) or not _MUNICIPALITY_RE.fullmatch(code):
        raise InvalidLegalWidthError("municipality_code debe ser un código INE de 5 dígitos")


def _positive_figure(value: float | None, field: str) -> None:
    if (
        value is None
        or isinstance(value, bool)
        or not isinstance(value, int | float)
        or not math.isfinite(value)
        or value <= 0
    ):
        raise InvalidLegalWidthError(f"{field} debe ser un número mayor que 0")
    if round(value, 2) != value:
        raise InvalidLegalWidthError(f"{field} lleva más de dos decimales")


@dataclass(frozen=True)
class ClassificationOrder:
    """Disposición del BOE del catálogo de un término: la que clasifica (o modifica la
    clasificación de) sus vías pecuarias o, desde #794 (ADR 0139), la que cumple una
    sentencia que anula otra orden del catálogo (`annuls`, solo en
    `cumplimiento_de_sentencia`). `survey_clause` es verdadero si su texto dice que la
    anchura «quedará definitivamente fijada al practicarse el deslinde»."""

    identifier: str
    kind: OrderKind
    order_date: date
    record_url: str
    pdf_url: str
    attribution: str
    survey_clause: bool
    provenance: Provenance
    annuls: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.identifier, str) or not BOE_IDENTIFIER_RE.fullmatch(self.identifier):
            raise InvalidLegalWidthError("identifier no cumple ^BOE-A-AAAA-N$")
        if self.kind not in ORDER_KINDS:
            raise InvalidLegalWidthError("kind no reconocido")
        if self.kind == "cumplimiento_de_sentencia":
            if not isinstance(self.annuls, str) or not BOE_IDENTIFIER_RE.fullmatch(self.annuls):
                raise InvalidLegalWidthError(
                    "annuls es obligatorio en cumplimiento_de_sentencia y cumple ^BOE-A-AAAA-N$"
                )
            if self.annuls == self.identifier:
                raise InvalidLegalWidthError("annuls no puede ser la propia orden")
            if self.survey_clause is not False:
                raise InvalidLegalWidthError(
                    "una orden de cumplimiento de sentencia no lleva la frase de deslinde"
                )
        elif self.annuls is not None:
            raise InvalidLegalWidthError("annuls solo vale en cumplimiento_de_sentencia")
        if self.record_url != boe_record_url(self.identifier):
            raise InvalidLegalWidthError("record_url no es la ficha del BOE de la orden")
        if not isinstance(self.pdf_url, str) or not BOE_PDF_URL_RE.fullmatch(self.pdf_url):
            raise InvalidLegalWidthError("pdf_url no es un PDF de la sede del BOE")
        if self.attribution != BOE_ATTRIBUTION:
            raise InvalidLegalWidthError("attribution no es la del BOE")
        if not isinstance(self.survey_clause, bool):
            raise InvalidLegalWidthError("survey_clause debe ser booleano")
        provenance = self.provenance
        if (
            provenance.source != BOE_SOURCE
            or provenance.url != self.pdf_url
            or provenance.license != BOE_REUSE_LICENSE
            or provenance.redistribution is not Redistribution.INTERNAL_ONLY
        ):
            raise InvalidLegalWidthError(
                "provenance debe ser la del BOE: fuente, PDF, licencia y uso interno"
            )
        if provenance.retrieved_at < self.order_date:
            raise InvalidLegalWidthError("la fecha de descarga es anterior a la de la orden")


@dataclass(frozen=True)
class LegalWidth:
    """Anchura de un tramo de la orden, siempre con su estado.

    - `fijada_en_orden` y `pendiente_de_deslinde`: `metres` > 0, sin mínimo.
    - `variable_con_minimo`: `minimum_m` > 0, sin `metres`.
    - `sin_anchura_en_orden`: ni `metres` ni mínimo.
    - `clasificacion_anulada` (#794, ADR 0139): ni `metres` ni mínimo; `annulled_by` es la
      orden de cumplimiento de sentencia que anula la clasificación. Solo este estado lo
      lleva."""

    section: int
    status: LegalWidthStatus
    metres: float | None = None
    minimum_m: float | None = None
    annulled_by: ClassificationOrder | None = None

    def __post_init__(self) -> None:
        if isinstance(self.section, bool) or not isinstance(self.section, int):
            raise InvalidLegalWidthError("section debe ser un entero")
        if self.section < 1:
            raise InvalidLegalWidthError("section empieza en 1")
        if self.status not in LEGAL_WIDTH_STATUSES:
            raise InvalidLegalWidthError("status no reconocido")
        if self.status in _WITH_FIGURE:
            _positive_figure(self.metres, "metres")
            if self.minimum_m is not None:
                raise InvalidLegalWidthError("minimum_m solo vale en variable_con_minimo")
        elif self.status == "variable_con_minimo":
            _positive_figure(self.minimum_m, "minimum_m")
            if self.metres is not None:
                raise InvalidLegalWidthError("metres no vale en variable_con_minimo")
        elif self.metres is not None or self.minimum_m is not None:
            raise InvalidLegalWidthError(f"{self.status} no lleva cifra")
        if self.status == "clasificacion_anulada":
            if not isinstance(self.annulled_by, ClassificationOrder):
                raise InvalidLegalWidthError("clasificacion_anulada exige annulled_by")
            if self.annulled_by.kind != "cumplimiento_de_sentencia":
                raise InvalidLegalWidthError(
                    "annulled_by debe ser una orden de cumplimiento de sentencia"
                )
        elif self.annulled_by is not None:
            raise InvalidLegalWidthError("annulled_by solo vale en clasificacion_anulada")


@dataclass(frozen=True)
class ClassifiedLivestockTrail:
    """Vía pecuaria tal como la recoge una orden: nombre como en la imagen del PDF,
    clase, anchuras por tramo (todas, en orden; nunca se reducen a una) y la orden."""

    name: str
    trail_class: LivestockTrailClass
    municipality_code: str
    widths: tuple[LegalWidth, ...]
    order: ClassificationOrder
    idem_trail_code: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not normalize_trail_name(self.name):
            raise InvalidLegalWidthError("name vacío")
        if self.trail_class not in LIVESTOCK_TRAIL_CLASSES:
            raise InvalidLegalWidthError("trail_class no reconocida")
        _check_municipality(self.municipality_code)
        if not self.widths:
            raise InvalidLegalWidthError("widths necesita al menos una anchura")
        if [w.section for w in self.widths] != list(range(1, len(self.widths) + 1)):
            raise InvalidLegalWidthError("los tramos deben ser 1..n consecutivos y en orden")
        if self.order.kind not in CLASSIFYING_ORDER_KINDS:
            raise InvalidLegalWidthError(
                "la orden de una vía debe ser de clasificación o de modificación"
            )
        statuses = {w.status for w in self.widths}
        if "clasificacion_anulada" in statuses:
            if statuses != {"clasificacion_anulada"}:
                raise InvalidLegalWidthError(
                    "o todos los tramos de una vía están anulados o ninguno"
                )
            annulling = {w.annulled_by for w in self.widths}
            if len(annulling) != 1:
                raise InvalidLegalWidthError(
                    "todos los tramos anulados de una vía citan la misma orden en annulled_by"
                )
            [annulment] = annulling
            assert annulment is not None
            if annulment.annuls != self.order.identifier:
                raise InvalidLegalWidthError("annulled_by no anula la orden de la vía")
        if self.order.survey_clause and "fijada_en_orden" in statuses:
            raise InvalidLegalWidthError(
                "en una orden con la frase de deslinde, toda anchura con cifra es "
                "pendiente_de_deslinde"
            )
        if not self.order.survey_clause and "pendiente_de_deslinde" in statuses:
            raise InvalidLegalWidthError(
                "pendiente_de_deslinde exige una orden con la frase de deslinde"
            )
        if self.idem_trail_code is not None and not IDEM_TRAIL_CODE_RE.fullmatch(
            self.idem_trail_code
        ):
            raise InvalidLegalWidthError("idem_trail_code no tiene la forma de un CD_VP")


@dataclass(frozen=True)
class LegalWidthCatalog:
    """Dato curado de un municipio: sus órdenes (cada una citada por alguna vía) y sus
    vías (nombres únicos por orden, ya normalizados)."""

    municipality_code: str
    orders: tuple[ClassificationOrder, ...]
    trails: tuple[ClassifiedLivestockTrail, ...]

    def __post_init__(self) -> None:
        _check_municipality(self.municipality_code)
        if not self.orders:
            raise InvalidLegalWidthError("el catálogo necesita al menos una orden")
        if not self.trails:
            raise InvalidLegalWidthError("el catálogo necesita al menos una vía")
        identifiers = [order.identifier for order in self.orders]
        if len(set(identifiers)) != len(identifiers):
            raise InvalidLegalWidthError("identificador de orden repetido")
        cited: set[str] = set()
        names: set[tuple[str, str]] = set()
        for trail in self.trails:
            if trail.municipality_code != self.municipality_code:
                raise InvalidLegalWidthError("una vía es de otro municipio")
            if trail.order not in self.orders:
                raise InvalidLegalWidthError("una vía cita una orden que el catálogo no declara")
            key = (trail.order.identifier, normalize_trail_name(trail.name))
            if key in names:
                raise InvalidLegalWidthError(
                    "dos vías de la misma orden con el mismo nombre normalizado"
                )
            names.add(key)
            cited.add(trail.order.identifier)
            for width in trail.widths:
                if width.annulled_by is None:
                    continue
                if width.annulled_by not in self.orders:
                    raise InvalidLegalWidthError(
                        "una anchura anulada cita una orden que el catálogo no declara"
                    )
                cited.add(width.annulled_by.identifier)
        by_id = {order.identifier: order for order in self.orders}
        for order in self.orders:
            if order.annuls is None:
                continue
            annulled = by_id.get(order.annuls)
            if annulled is None:
                raise InvalidLegalWidthError("una orden anula otra que el catálogo no declara")
            if annulled.order_date >= order.order_date:
                raise InvalidLegalWidthError("una orden anula otra de fecha igual o posterior")
        if cited != set(identifiers):
            raise InvalidLegalWidthError("una orden no la cita ninguna vía")


@dataclass(frozen=True)
class LegalWidthUnitRef:
    """Unidad asociable del catálogo: (vía, tramo), o (vía, None) si la vía tiene una
    sola anchura. `name` es el de la orden."""

    order_id: str
    name: str
    section: int | None

    def sort_key(self) -> tuple[str, str, int]:
        return (self.order_id, self.name, self.section or 0)


@dataclass(frozen=True)
class LegalWidthMatch:
    """Resultado de un tramo de la IDEM. `unit` y `width` solo si `casada`;
    `candidates` (≥ 2) solo si `ambigua`; `reason` (una de las `REASON_*`) solo si
    `sin_casar`. `trail_code_discrepancy` no cambia el resultado."""

    trail_code: str
    idem_name: str
    trail_type: str
    section: int | None
    outcome: AssociationOutcome
    reason: str | None = None
    unit: LegalWidthUnitRef | None = None
    width: LegalWidth | None = None
    order: ClassificationOrder | None = None
    candidates: tuple[LegalWidthUnitRef, ...] = ()
    trail_code_discrepancy: bool = False


@dataclass(frozen=True)
class MunicipalLegalWidthReport:
    """Asociación de un municipio: un resultado por tramo de la IDEM del mismo `CD_MUNI`
    (ordenados por `trail_code`), las unidades huérfanas y cuántos tramos de otro
    `CD_MUNI` tienen pieza en el término (no se asocian)."""

    municipality_code: str
    municipality_name: str
    has_catalog: bool
    matches: tuple[LegalWidthMatch, ...]
    orphans: tuple[LegalWidthUnitRef, ...]
    other_municipality_trails: int

    def count(self, outcome: AssociationOutcome) -> int:
        return sum(1 for match in self.matches if match.outcome == outcome)


def normalize_trail_name(name: str) -> str:
    """NFC → NFD sin marcas combinantes (ñ→n, á→a) → casefold → espacios internos
    colapsados → sin puntuación ni espacios de borde. Las comas internas se conservan."""
    decomposed = unicodedata.normalize("NFD", unicodedata.normalize("NFC", name))
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    collapsed = " ".join(stripped.casefold().split())
    return collapsed.strip(_EDGE_CHARACTERS)


def split_idem_section(name: str, trail_code: str) -> tuple[str, int | None, bool]:
    """Quita el sufijo de tramo («. Tramo 1º», «.(Tramo 1)») del nombre de la IDEM y lee
    el tramo de `CD_VP` («,1»). Devuelve (nombre sin sufijo, tramo, conflicto): si hay
    tramo en los dos sitios y difieren, conflicto y tramo `None`; si solo hay uno, ese."""
    nfc = unicodedata.normalize("NFC", name)
    name_match = _IDEM_SECTION_RE.search(nfc)
    code_match = _TRAIL_CODE_SECTION_RE.search(trail_code)
    base = nfc[: name_match.start()] if name_match else nfc
    from_name = int(name_match.group(1)) if name_match else None
    from_code = int(code_match.group(1)) if code_match else None
    if from_name is not None and from_code is not None and from_name != from_code:
        return base, None, True
    return base, from_name if from_name is not None else from_code, False


_Units = dict[
    tuple[str, int | None], list[tuple[LegalWidthUnitRef, LegalWidth, ClassifiedLivestockTrail]]
]


def _units(catalog: LegalWidthCatalog) -> _Units:
    by_key: _Units = {}
    for trail in catalog.trails:
        normalized = normalize_trail_name(trail.name)
        single = len(trail.widths) == 1
        for width in trail.widths:
            section = None if single else width.section
            unit = LegalWidthUnitRef(trail.order.identifier, trail.name, section)
            by_key.setdefault((normalized, section), []).append((unit, width, trail))
    return by_key


def _match(
    trail_code: str,
    idem_name: str,
    trail_type: str,
    section: int | None,
    outcome: AssociationOutcome,
    *,
    reason: str | None = None,
    unit: LegalWidthUnitRef | None = None,
    width: LegalWidth | None = None,
    order: ClassificationOrder | None = None,
    candidates: tuple[LegalWidthUnitRef, ...] = (),
    discrepancy: bool = False,
) -> LegalWidthMatch:
    return LegalWidthMatch(
        trail_code=trail_code,
        idem_name=idem_name,
        trail_type=trail_type,
        section=section,
        outcome=outcome,
        reason=reason,
        unit=unit,
        width=width,
        order=order,
        candidates=candidates,
        trail_code_discrepancy=discrepancy,
    )


def _match_section(
    trail_code: str, idem_name: str, trail_type: str, units: _Units
) -> LegalWidthMatch:
    """Reglas 3–6 de `associate_legal_widths` para un tramo, con catálogo."""
    base, section, conflict = split_idem_section(idem_name, trail_code)
    if livestock_trail_role(trail_type, trail_code) == "anejo":
        return _match(trail_code, idem_name, trail_type, section, "sin_casar", reason=REASON_ANEJO)
    if conflict:
        return _match(
            trail_code, idem_name, trail_type, section, "sin_casar", reason=REASON_TRAMO_CONFLICT
        )
    found = units.get((normalize_trail_name(base), section), [])
    if not found:
        return _match(
            trail_code, idem_name, trail_type, section, "sin_casar", reason=REASON_NO_MATCH
        )
    if len(found) == 1:
        [(unit, width, curated)] = found
        discrepancy = (
            curated.idem_trail_code is not None
            and curated.idem_trail_code != trail_code.split(",")[0]
        )
        return _match(
            trail_code,
            idem_name,
            trail_type,
            section,
            "casada",
            unit=unit,
            width=width,
            order=curated.order,
            discrepancy=discrepancy,
        )
    candidates = tuple(sorted((u for u, _, _ in found), key=LegalWidthUnitRef.sort_key))
    return _match(trail_code, idem_name, trail_type, section, "ambigua", candidates=candidates)


def match_idem_section(
    municipality_code: str,
    trail_code: str,
    idem_name: str,
    trail_type: str,
    catalog: LegalWidthCatalog | None,
) -> LegalWidthMatch:
    """Asociación exacta de UN tramo de la IDEM del municipio con el dato curado: las
    reglas 2–6 de `associate_legal_widths` (historia #290, ADR 0085). Quien llama decide
    que el tramo es del municipio. Sin catálogo, `sin_casar` con `REASON_NO_ORDER` sin
    clasificar el tipo; un `DS_TIPO` desconocido propaga `UnknownLivestockTrailTypeError`."""
    _check_municipality(municipality_code)
    if catalog is None:
        section = split_idem_section(idem_name, trail_code)[1]
        return _match(
            trail_code, idem_name, trail_type, section, "sin_casar", reason=REASON_NO_ORDER
        )
    if catalog.municipality_code != municipality_code:
        raise InvalidLegalWidthError("el catálogo es de otro municipio")
    return _match_section(trail_code, idem_name, trail_type, _units(catalog))


def unit_legal_width(
    catalog: LegalWidthCatalog, unit: LegalWidthUnitRef
) -> tuple[LegalWidth, ClassificationOrder]:
    """Anchura y orden de una unidad del catálogo (las candidatas de un `ambigua`).
    `InvalidLegalWidthError` si la unidad no es del catálogo."""
    for trail in catalog.trails:
        if trail.order.identifier != unit.order_id or trail.name != unit.name:
            continue
        if unit.section is None and len(trail.widths) == 1:
            return trail.widths[0], trail.order
        if unit.section is not None and len(trail.widths) > 1:
            for width in trail.widths:
                if width.section == unit.section:
                    return width, trail.order
    raise InvalidLegalWidthError("la unidad no es del catálogo")


def associate_legal_widths(
    municipality_code: str,
    trails: Sequence[LivestockTrail],
    catalog: LegalWidthCatalog | None,
) -> tuple[tuple[LegalWidthMatch, ...], tuple[LegalWidthUnitRef, ...]]:
    """Asocia cada tramo de la IDEM del municipio con el dato curado (ADR 0073).

    1. Solo los tramos con `municipality_code` igual, sin repetir `trail_code`.
    2. Sin catálogo, todos `sin_casar` con `REASON_NO_ORDER` (anejos incluidos), sin
       clasificar el tipo y sin huérfanas.
    3. Con catálogo, un anejo sale `sin_casar` con `REASON_ANEJO`; un `DS_TIPO`
       desconocido propaga `UnknownLivestockTrailTypeError`.
    4. Tramo contradictorio entre nombre y `CD_VP`: `sin_casar` con `REASON_TRAMO_CONFLICT`.
    5. Igualdad exacta de clave (nombre normalizado, tramo): 0 → `sin_casar`,
       1 → `casada`, ≥ 2 → `ambigua` con todas las candidatas, sin elegir.
    6. `trail_code_discrepancy` si está casada y el `CD_VP` curado difiere.
    7. Huérfanas: unidades que no salen en ninguna casada ni como candidata.

    Las reglas 2–6 de un tramo son `match_idem_section` (#290)."""
    _check_municipality(municipality_code)
    own: dict[str, LivestockTrail] = {}
    for trail in trails:
        if trail.municipality_code == municipality_code and trail.trail_code not in own:
            own[trail.trail_code] = trail
    ordered = [own[code] for code in sorted(own)]

    if catalog is None:
        matches = tuple(
            match_idem_section(
                municipality_code, trail.trail_code, trail.name, trail.trail_type, None
            )
            for trail in ordered
        )
        return matches, ()
    if catalog.municipality_code != municipality_code:
        raise InvalidLegalWidthError("el catálogo es de otro municipio")

    units = _units(catalog)
    used: set[LegalWidthUnitRef] = set()
    results: list[LegalWidthMatch] = []
    for trail in ordered:
        match = _match_section(trail.trail_code, trail.name, trail.trail_type, units)
        if match.unit is not None:
            used.add(match.unit)
        used.update(match.candidates)
        results.append(match)
    orphans = tuple(
        sorted(
            (unit for found in units.values() for unit, _, _ in found if unit not in used),
            key=LegalWidthUnitRef.sort_key,
        )
    )
    return tuple(results), orphans


def format_metres(value: float) -> str:
    """Cifra con coma decimal y como mucho dos decimales («20,89», «6»)."""
    return f"{value:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def describe_legal_width(width: LegalWidth, order: ClassificationOrder) -> str:
    """Única fuente de texto de una anchura: siempre con su estado y su orden."""
    identifier = order.identifier
    if width.status == "pendiente_de_deslinde":
        assert width.metres is not None
        return (
            f"{format_metres(width.metres)} m según la orden {identifier}; la orden dice que "
            "la anchura quedará definitivamente fijada al practicarse el deslinde"
        )
    if width.status == "fijada_en_orden":
        assert width.metres is not None
        return f"{format_metres(width.metres)} m según la orden {identifier}"
    if width.status == "variable_con_minimo":
        assert width.minimum_m is not None
        return (
            f"variable, mínimo {format_metres(width.minimum_m)} m según la orden "
            f"{identifier}; la determina el deslinde"
        )
    if width.status == "clasificacion_anulada":
        assert width.annulled_by is not None
        return (
            "clasificación anulada por sentencia (orden "
            f"{width.annulled_by.identifier}); la orden {identifier} que la clasificaba no rige "
            "para esta vía; sin anchura vigente"
        )
    return f"la orden {identifier} no da anchura"

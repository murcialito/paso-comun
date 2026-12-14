"""Estado jurídico de las vías pecuarias como dato curado — historia #390, ADR 0082.

El dato es la transcripción humana, en `curated/vias_pecuarias/<ine>/estado_juridico.json`,
de las disposiciones de los boletines (BOE, BOCM y BOPM) que clasifican, deslindan o
amojonan una vía, o que recogen un antecedente municipal. Es un indicio a verificar, nunca
un dictamen: «no localizado» describe lo que se buscó, no lo que hay.

- Cada acto tiene un tipo cerrado, su fecha (la del texto, distinta de la de publicación),
  su disposición y su alcance por tramo de la IDEM.
- Una clasificación cita por identificador una orden de `anchuras.json` (ADR 0073) y toma de
  ella la fecha y la URL: no se copia.
- El estado de una unidad (vía, o vía y tramo) se deduce solo de los actos que la alcanzan,
  con la prioridad de `TRAIL_LEGAL_STATES`.
- La asociación con la IDEM reutiliza la de ADR 0073: nombre normalizado y tramo exactos,
  nunca por parecido ni con un LLM; `CD_VP` no decide.
- `describe_legal_status` es la única fuente de texto de un estado. Textos internos hasta #399.

Desde #794 (ADR 0139) un acto `clasificacion_anulada_sentencia` cita, como una
clasificación, una orden de `anchuras.json`: la de cumplimiento de sentencia que anula la
clasificación de la vía. Una clasificación anulada no cuenta como clasificación: la unidad
queda `sin_clasificacion_vigente_localizada` salvo que otro acto mande más.

Desde #618 (ADR 0113) un acto puede citar también la hoja del inventario de vías pecuarias
de la Comunidad de Madrid (`InventoryDisposition`, origen `inventario_comunidad`): no es una
disposición oficial, no tiene boletín ni fecha de publicación, y solo la citan
`clasificacion`, `deslinde_aprobado` y `amojonamiento`, con fecha de día. Pesa como un acto
de boletín del mismo tipo.
"""

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal, get_args

from parcel_intel.domain.legal_width import (
    BOE_IDENTIFIER_RE,
    BOE_REUSE_LICENSE,
    BOE_SOURCE,
    CLASSIFYING_ORDER_KINDS,
    REASON_NO_MATCH,
    REASON_TRAMO_CONFLICT,
    AssociationOutcome,
    ClassificationOrder,
    LegalWidthCatalog,
    boe_record_url,
    normalize_trail_name,
    split_idem_section,
)
from parcel_intel.domain.livestock_trail import LivestockTrail, livestock_trail_role
from parcel_intel.domain.ownership_terms import OWNERSHIP_TERMS
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_card import banned_words_in

LegalActKind = Literal[
    "clasificacion",
    "deslinde_inicio",
    "deslinde_informacion_publica",
    "deslinde_aprobado",
    "amojonamiento",
    "antecedente_acuerdo_municipal",
    "clasificacion_anulada_sentencia",
    "referencia_clasificacion",
]
TrailLegalState = Literal[
    "deslindada",
    "deslinde_sin_tramo_asignado",
    "deslinde_en_tramitacion",
    "clasificada_sin_deslinde_localizado",
    "sin_clasificacion_vigente_localizada",
    "antecedente_sin_deslinde_aprobado",
    "referencia_clasificacion_bocm",
    "sin_datos",
]
"""En este orden = prioridad (CA4)."""
Bulletin = Literal["BOE", "BOCM", "BOPM"]
DispositionOrigin = Literal["boletin", "inventario_comunidad", "bocm_historico"]
DatePrecision = Literal["dia", "mes"]
ScopeKind = Literal["via_completa", "tramos", "sin_tramo_asignado"]

LEGAL_ACT_KINDS: tuple[LegalActKind, ...] = get_args(LegalActKind)
TRAIL_LEGAL_STATES: tuple[TrailLegalState, ...] = get_args(TrailLegalState)
BULLETINS: tuple[Bulletin, ...] = get_args(Bulletin)
DISPOSITION_ORIGINS: tuple[DispositionOrigin, ...] = get_args(DispositionOrigin)
DATE_PRECISIONS: tuple[DatePrecision, ...] = get_args(DatePrecision)
SCOPE_KINDS: tuple[ScopeKind, ...] = get_args(ScopeKind)
SURVEY_KINDS: frozenset[LegalActKind] = frozenset(
    {"deslinde_inicio", "deslinde_informacion_publica", "deslinde_aprobado"}
)
_IN_PROGRESS_KINDS: frozenset[LegalActKind] = frozenset(
    {"deslinde_inicio", "deslinde_informacion_publica"}
)
WIDTH_ORDER_ACT_KINDS: frozenset[LegalActKind] = frozenset(
    {"clasificacion", "clasificacion_anulada_sentencia"}
)
"""Actos de boletín que citan una orden de `anchuras.json` y toman de ella fecha y URL."""
INVENTORY_ACT_KINDS: frozenset[LegalActKind] = frozenset(
    {"clasificacion", "deslinde_aprobado", "amojonamiento"}
)
"""Lo que recoge la hoja del inventario (ADR 0113 §2): ni inicio, ni información pública,
ni antecedentes."""
HISTORIC_ACT_KINDS: frozenset[LegalActKind] = frozenset(
    {"referencia_clasificacion", "amojonamiento"}
)
"""Lo que puede citar un hallazgo revisado del BOCM histórico (#810): `referencia_clasificacion`
(consta una referencia a la orden de clasificación, sin haber leído la orden; no es una
clasificación) y `amojonamiento`. No lleva fecha propia: es la del boletín."""
HistoricFindingAct = Literal["amojonamiento", "referencia_clasificacion"]
HISTORIC_FINDING_ACT: dict[LegalActKind, HistoricFindingAct] = {
    "amojonamiento": "amojonamiento",
    "referencia_clasificacion": "referencia_clasificacion",
}
"""Acto del hallazgo que tiene que citar cada tipo de acto de origen `bocm_historico`."""

LEGAL_STATUS_FILE_NAME = "estado_juridico.json"

BOCM_IDENTIFIER_RE = re.compile(r"BOCM-(\d{4})(\d{2})(\d{2})-([1-9]\d*)")
BOPM_IDENTIFIER_RE = re.compile(r"BOPM-(\d{4})(\d{2})(\d{2})-p([1-9]\d*)")
"""Identificador propio del BOPM: fecha del número y página."""
BOPM_URL_PREFIX = "https://bibliotecavirtualmadrid.comunidad.madrid/bvmadrid_publicacion/es/"
BOCM_SOURCE = "BOCM"
BOPM_SOURCE = "BOPM (Biblioteca Digital de Madrid)"
BOCM_LICENSE = (
    "Sin condiciones de reutilización publicadas en el aviso legal del BOCM "
    "(consultado el 2026-11-29); solo datos de cita, uso interno"
)
BOPM_LICENSE = "Obra de dominio público (Public Domain Mark 1.0), Biblioteca Digital de Madrid"
BULLETIN_SOURCE: dict[Bulletin, str] = {
    "BOE": BOE_SOURCE,
    "BOCM": BOCM_SOURCE,
    "BOPM": BOPM_SOURCE,
}
BULLETIN_LICENSE: dict[Bulletin, str] = {
    "BOE": BOE_REUSE_LICENSE,
    "BOCM": BOCM_LICENSE,
    "BOPM": BOPM_LICENSE,
}
HISTORIC_IDENTIFIER_RE = re.compile(r"bh-\d{3,}")
"""Identificador de un hallazgo de `curated/bocm_historico/hallazgos.json` (#810)."""
HISTORIC_SOURCE = "BOCM, boletín completo (capa de OCR del PDF)"
HISTORIC_PDF_DIRECTORY = "https://www.bocm.es/boletin/CM_Boletin_BOCM/"
INVENTORY_IDENTIFIER_RE = re.compile(r"INVENTARIO-VP-CM-(\d{4})-(0[1-9]|1[0-2])")
"""Identificador de una edición de la hoja del inventario: año y mes de «Datos a …»."""
INVENTORY_URL_PREFIX = (
    "https://www.comunidad.madrid/transparencia/sites/default/files/open-data/downloads/"
)
INVENTORY_SOURCE = "Comunidad de Madrid, Portal de Transparencia, inventario de vías pecuarias"
INVENTORY_LICENSE = (
    "La Comunidad de Madrid permite la reutilización de todos los contenidos y datos "
    "difundidos por medio de este sitio, siempre que no se indique lo contrario, a condición "
    "de que no se altere el contenido de la información, no se modifique o desnaturalice el "
    "sentido de la información, se mencione la fuente, se indique la fecha de extracción o uso "
    "de la información, y no se pueda deducir que la Comunidad de Madrid patrocina o apoya la "
    "actividad en la que se reutiliza la información."
)
"""Literal del aviso legal del Portal de Transparencia (= `licencia_literal` de la fixture
de #604; un test lo compara)."""
BOCM_FIRST_DAY = date(1983, 1, 1)
BOPM_LAST_DAY = date(1983, 12, 31)
MAX_SECTION_DESCRIPTION = 200
MAX_TRAIL_NAME = 120

# Marcas vetadas en `tramo_descrito` (palabra entera, sin distinguir mayúsculas ni tildes),
# además de `banned_words_in`, `OWNERSHIP_TERMS` y las expresiones catastrales. Es la única
# lista de este módulo que nombra esas palabras: los tests de vocabulario la excluyen.
PERSON_MARKERS: tuple[str, ...] = (
    "don",
    "doña",
    "dña",
    "sr",
    "sra",
    "s.l",
    "s.a",
    "s.l.u",
    "sociedad",
    "herederos",
    "hermanos",
    "finca",
    "parcela",
    "polígono",
)

ACT_LABELS: dict[LegalActKind, str] = {
    "clasificacion": "clasificación",
    "deslinde_inicio": "inicio del deslinde",
    "deslinde_informacion_publica": "información pública del deslinde",
    "deslinde_aprobado": "aprobación del deslinde",
    "amojonamiento": "amojonamiento",
    "antecedente_acuerdo_municipal": "acuerdo municipal de deslinde",
    "clasificacion_anulada_sentencia": "clasificación anulada por sentencia",
    "referencia_clasificacion": "referencia a la orden de clasificación",
}

REASON_NO_FILE = "sin fichero de estado jurídico"
REASON_ANEJO = "anejo: el estado jurídico se cura por vía"

_MONTHS = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)
MONTH_NAMES: tuple[str, ...] = _MONTHS
"""Nombres de los meses en minúscula, de enero a diciembre."""
_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_PUNCTUATION = frozenset(" .,;:()«»\"'ºª/-")


class InvalidLegalStatusError(ValueError):
    """Un acto, vía, disposición o catálogo no cumple sus invariantes. El mensaje nombra
    el campo y la posición y nunca repite el valor rechazado."""


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", unicodedata.normalize("NFC", text).casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


_MARKER_RES = tuple(
    re.compile(rf"(?<!\w){re.escape(_fold(marker))}(?!\w)") for marker in PERSON_MARKERS
)


def bocm_pdf_url(identifier: str) -> str:
    """URL canónica del PDF de una disposición del BOCM (la de `url_pdf` de su XML)."""
    match = BOCM_IDENTIFIER_RE.fullmatch(identifier)
    if match is None:
        raise InvalidLegalStatusError("identifier no cumple ^BOCM-AAAAMMDD-N$")
    year, month, day, _ = match.groups()
    return f"https://www.bocm.es/boletin/CM_Orden_BOCM/{year}/{month}/{day}/{identifier}.PDF"


def bulletin_of(identifier: str) -> Bulletin | None:
    """Boletín cuyo formato de identificador cumple `identifier`, o None."""
    if BOE_IDENTIFIER_RE.fullmatch(identifier):
        return "BOE"
    if BOCM_IDENTIFIER_RE.fullmatch(identifier):
        return "BOCM"
    if BOPM_IDENTIFIER_RE.fullmatch(identifier):
        return "BOPM"
    return None


def inventory_edition(identifier: str) -> tuple[int, int] | None:
    """(año, mes) de la edición de un `INVENTARIO-VP-CM-AAAA-MM`, o None."""
    match = INVENTORY_IDENTIFIER_RE.fullmatch(identifier)
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2))


def format_edition(year: int, month: int) -> str:
    """«mayo de 2026»."""
    return f"{_MONTHS[month - 1]} de {year}"


def disposition_origin(identifier: str) -> DispositionOrigin | None:
    """`boletin` si `identifier` tiene el formato de un boletín, `inventario_comunidad` si
    es el de una edición del inventario; None si ninguno."""
    if bulletin_of(identifier) is not None:
        return "boletin"
    if inventory_edition(identifier) is not None:
        return "inventario_comunidad"
    if HISTORIC_IDENTIFIER_RE.fullmatch(identifier):
        return "bocm_historico"
    return None


def _identifier_date(identifier: str) -> date | None:
    match = BOCM_IDENTIFIER_RE.fullmatch(identifier) or BOPM_IDENTIFIER_RE.fullmatch(identifier)
    if match is None:
        return None
    year, month, day, _ = match.groups()
    try:
        return date(int(year), int(month), int(day))
    except ValueError:
        return None


def section_description_problem(text: object) -> str | None:
    """Motivo, sin el valor, por el que `text` no vale como `tramo_descrito`; o None.

    Texto no vacío, de hasta `MAX_SECTION_DESCRIPTION` caracteres, solo con letras, dígitos,
    espacio y `. , ; : ( ) « » " ' º ª / -`, sin dobles espacios ni espacios de borde, sin
    referencia catastral ni localizador y sin palabras vetadas ni `PERSON_MARKERS`.
    No reconoce nombres de persona (lección de #288): el filtro es la lista cerrada de
    caracteres, las marcas y que ningún mensaje repita el valor."""
    if not isinstance(text, str) or not text.strip():
        return "debe ser texto no vacío"
    if len(text) > MAX_SECTION_DESCRIPTION:
        return f"pasa de {MAX_SECTION_DESCRIPTION} caracteres"
    if text != text.strip() or "  " in text:
        return "lleva espacios de borde o dobles"
    if any(not (c.isalpha() or c.isdigit() or c in _PUNCTUATION) for c in text):
        return "lleva caracteres fuera de la lista cerrada"
    if CADASTRAL_REFERENCE_RE.search(text) or PARCEL_LOCATOR_RE.search(text):
        return "contiene una referencia catastral o un localizador de parcela"
    folded = _fold(text)
    if banned_words_in(text) or any(_fold(term) in folded for term in OWNERSHIP_TERMS):
        return "contiene una palabra vetada"
    if any(marker.search(folded) for marker in _MARKER_RES):
        return "contiene una marca de persona, sociedad o terreno"
    return None


def trail_name_problem(text: object) -> str | None:
    """Motivo, sin el valor, por el que `text` no vale como nombre de vía; o None."""
    if not isinstance(text, str) or not normalize_trail_name(text):
        return "debe ser texto no vacío"
    if len(text) > MAX_TRAIL_NAME:
        return f"pasa de {MAX_TRAIL_NAME} caracteres"
    if text != text.strip() or "  " in text:
        return "lleva espacios de borde o dobles"
    if CADASTRAL_REFERENCE_RE.search(text) or PARCEL_LOCATOR_RE.search(text):
        return "contiene una referencia catastral o un localizador de parcela"
    if banned_words_in(text):
        return "contiene una palabra vetada"
    return None


def _check_municipality(code: object) -> None:
    if not isinstance(code, str) or not _MUNICIPALITY_RE.fullmatch(code):
        raise InvalidLegalStatusError("municipality_code debe ser un código INE de 5 dígitos")


@dataclass(frozen=True)
class BulletinDisposition:
    """Disposición de un boletín citada por un acto que no es clasificación.

    BOCM y BOPM: `published_on` es la fecha del identificador. BOE: se declara aparte.
    `url`: BOCM, `bocm_pdf_url`; BOE, `boe_record_url`; BOPM, bajo `BOPM_URL_PREFIX`."""

    identifier: str
    bulletin: Bulletin
    published_on: date
    url: str
    provenance: Provenance

    def __post_init__(self) -> None:
        if self.bulletin not in BULLETINS:
            raise InvalidLegalStatusError("bulletin no reconocido")
        if not isinstance(self.identifier, str) or bulletin_of(self.identifier) != self.bulletin:
            raise InvalidLegalStatusError("identifier no cumple el formato de su boletín")
        if not isinstance(self.published_on, date):
            raise InvalidLegalStatusError("published_on debe ser una fecha")
        if self.bulletin == "BOE":
            if self.url != boe_record_url(self.identifier):
                raise InvalidLegalStatusError("url no es la ficha del BOE de la disposición")
        else:
            if _identifier_date(self.identifier) != self.published_on:
                raise InvalidLegalStatusError(
                    "published_on no coincide con la fecha del identificador"
                )
            if self.bulletin == "BOCM":
                if self.published_on < BOCM_FIRST_DAY:
                    raise InvalidLegalStatusError("el BOCM empieza en 1983")
                if self.url != bocm_pdf_url(self.identifier):
                    raise InvalidLegalStatusError("url no es el PDF canónico del BOCM")
            else:
                if self.published_on > BOPM_LAST_DAY:
                    raise InvalidLegalStatusError("el BOPM termina en 1983")
                if (
                    not isinstance(self.url, str)
                    or not self.url.startswith(BOPM_URL_PREFIX)
                    or len(self.url) == len(BOPM_URL_PREFIX)
                    or any(c.isspace() for c in self.url)
                ):
                    raise InvalidLegalStatusError("url no es de la Biblioteca Digital de Madrid")
        provenance = self.provenance
        if (
            provenance.source != BULLETIN_SOURCE[self.bulletin]
            or provenance.url != self.url
            or provenance.license != BULLETIN_LICENSE[self.bulletin]
            or provenance.redistribution is not Redistribution.INTERNAL_ONLY
        ):
            raise InvalidLegalStatusError(
                "provenance debe ser la del boletín: fuente, URL, licencia y uso interno"
            )
        if provenance.retrieved_at < self.published_on:
            raise InvalidLegalStatusError("la fecha de descarga es anterior a la de publicación")

    @property
    def page(self) -> int | None:
        """Página del BOPM, del identificador; None en los demás boletines."""
        match = BOPM_IDENTIFIER_RE.fullmatch(self.identifier)
        return int(match.group(4)) if match else None


@dataclass(frozen=True)
class InventoryDisposition:
    """Edición de la hoja del inventario de vías pecuarias de la Comunidad de Madrid citada
    por actos (ADR 0113). No es una disposición oficial: no tiene boletín, fecha de
    publicación ni página. `extracted_on` es la fecha de extracción que exige el aviso
    legal; `provenance` es la de la hoja (fuente, URL, fecha de extracción, licencia literal
    y uso interno: el fichero curado es interno y solo salen datos de cita)."""

    identifier: str
    url: str
    extracted_on: date
    provenance: Provenance

    def __post_init__(self) -> None:
        edition = inventory_edition(self.identifier) if isinstance(self.identifier, str) else None
        if edition is None:
            raise InvalidLegalStatusError("identifier no cumple ^INVENTARIO-VP-CM-AAAA-MM$")
        if (
            not isinstance(self.url, str)
            or not self.url.startswith(INVENTORY_URL_PREFIX)
            or not self.url.endswith(".xlsx")
            or len(self.url) <= len(INVENTORY_URL_PREFIX) + len(".xlsx")
            or any(c.isspace() for c in self.url)
        ):
            raise InvalidLegalStatusError(
                "url no es una descarga del Portal de Transparencia de la Comunidad de Madrid"
            )
        if not isinstance(self.extracted_on, date):
            raise InvalidLegalStatusError("extracted_on debe ser una fecha")
        if self.extracted_on < date(edition[0], edition[1], 1):
            raise InvalidLegalStatusError(
                "la fecha de extracción es anterior a la edición del inventario"
            )
        provenance = self.provenance
        if (
            provenance.source != INVENTORY_SOURCE
            or provenance.url != self.url
            or provenance.retrieved_at != self.extracted_on
            or provenance.license != INVENTORY_LICENSE
            or provenance.redistribution is not Redistribution.INTERNAL_ONLY
        ):
            raise InvalidLegalStatusError(
                "provenance debe ser la del inventario: fuente, URL, fecha de extracción, "
                "licencia y uso interno"
            )


@dataclass(frozen=True)
class HistoricDisposition:
    """Hallazgo revisado del BOCM histórico 1983–2008 citado por actos (#810, ADR 0141).

    No es una disposición transcrita: es una cita (boletín, fecha, página, URL) de un
    hallazgo que el fundador ha revisado. `published_on` es la fecha del boletín;
    `finding_act` el acto del hallazgo (`amojonamiento` o `referencia_clasificacion`);
    `provenance`, la del boletín (fuente, URL, fecha de descarga, licencia y uso interno)."""

    identifier: str
    published_on: date
    page: int
    url: str
    finding_act: HistoricFindingAct
    provenance: Provenance

    def __post_init__(self) -> None:
        if not isinstance(self.identifier, str) or not HISTORIC_IDENTIFIER_RE.fullmatch(
            self.identifier
        ):
            raise InvalidLegalStatusError("identifier no cumple ^bh-NNN$")
        if not isinstance(self.published_on, date) or self.published_on < BOCM_FIRST_DAY:
            raise InvalidLegalStatusError("el boletín del hallazgo es anterior a 1983")
        if isinstance(self.page, bool) or not isinstance(self.page, int) or self.page < 1:
            raise InvalidLegalStatusError("page debe ser un entero mayor que 0")
        if (
            not isinstance(self.url, str)
            or not self.url.startswith(HISTORIC_PDF_DIRECTORY)
            or any(c.isspace() for c in self.url)
        ):
            raise InvalidLegalStatusError("url no es un PDF del BOCM")
        if self.finding_act not in HISTORIC_FINDING_ACT.values():
            raise InvalidLegalStatusError("acto del hallazgo no admitido")
        provenance = self.provenance
        if (
            provenance.source != HISTORIC_SOURCE
            or provenance.url != self.url
            or provenance.license != BOCM_LICENSE
            or provenance.redistribution is not Redistribution.INTERNAL_ONLY
        ):
            raise InvalidLegalStatusError(
                "provenance debe ser la del BOCM histórico: fuente, URL, licencia y uso interno"
            )
        if provenance.retrieved_at < self.published_on:
            raise InvalidLegalStatusError("la fecha de descarga es anterior a la del boletín")


Disposition = BulletinDisposition | InventoryDisposition | HistoricDisposition


@dataclass(frozen=True)
class ActScope:
    """A qué tramos de la IDEM alcanza un acto: la vía entera, unos tramos (≥ 1, únicos y
    ascendentes) o una parte que el dato no asigna a ningún tramo."""

    kind: ScopeKind
    sections: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if self.kind not in SCOPE_KINDS:
            raise InvalidLegalStatusError("alcance no reconocido")
        if self.kind != "tramos":
            if self.sections:
                raise InvalidLegalStatusError("solo un alcance por tramos lleva tramos")
            return
        if not self.sections:
            raise InvalidLegalStatusError("un alcance por tramos necesita al menos un tramo")
        for section in self.sections:
            if isinstance(section, bool) or not isinstance(section, int) or section < 1:
                raise InvalidLegalStatusError("cada tramo debe ser un entero mayor que 0")
        if list(self.sections) != sorted(set(self.sections)):
            raise InvalidLegalStatusError("los tramos deben ser únicos y ascendentes")

    def covers(self, section: int | None) -> bool:
        if self.kind == "via_completa":
            return True
        if self.kind == "tramos":
            return section in self.sections
        return False

    def section_set(self, section_count: int) -> frozenset[int]:
        """Tramos asignados (vacío si `sin_tramo_asignado`)."""
        if self.kind == "via_completa":
            return frozenset(range(1, section_count + 1))
        return frozenset(self.sections)


@dataclass(frozen=True)
class CuratedLegalAct:
    """Acto tal como está en el fichero, sin resolver la clasificación.

    `clasificacion`: `disposition_id` es un `BOE-A-…` de `anchuras.json` y no lleva fecha,
    o (ADR 0113) un `INVENTARIO-VP-CM-AAAA-MM` declarado, con fecha de día.
    `clasificacion_anulada_sentencia` (ADR 0139): siempre un `BOE-A-…` de `anchuras.json`,
    sin fecha.
    El resto: `disposition_id` es el de una disposición declarada y la fecha es obligatoria;
    con precisión de mes, la fecha es el día 1. Un acto de inventario solo es
    `clasificacion`, `deslinde_aprobado` o `amojonamiento`, con precisión de día."""

    kind: LegalActKind
    disposition_id: str
    scope: ActScope
    act_date: date | None
    date_precision: DatePrecision = "dia"
    section_description: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in LEGAL_ACT_KINDS:
            raise InvalidLegalStatusError("tipo no reconocido")
        if self.date_precision not in DATE_PRECISIONS:
            raise InvalidLegalStatusError("precisión de fecha no reconocida")
        if not isinstance(self.disposition_id, str):
            raise InvalidLegalStatusError("disposicion debe ser un identificador")
        if self.origin == "bocm_historico":
            if self.kind not in HISTORIC_ACT_KINDS:
                raise InvalidLegalStatusError(
                    "un acto del BOCM histórico solo puede ser referencia_clasificacion o "
                    "amojonamiento"
                )
            if self.act_date is not None or self.date_precision != "dia":
                raise InvalidLegalStatusError("un acto del BOCM histórico no lleva fecha")
            if self.kind == "referencia_clasificacion" and self.scope.kind == "sin_tramo_asignado":
                raise InvalidLegalStatusError(
                    "una referencia a la clasificación no admite el alcance sin_tramo_asignado"
                )
        elif self.origin == "inventario_comunidad":
            if self.kind not in INVENTORY_ACT_KINDS:
                raise InvalidLegalStatusError(
                    "un acto de inventario solo puede ser clasificacion, deslinde_aprobado o "
                    "amojonamiento"
                )
            if not isinstance(self.act_date, date):
                raise InvalidLegalStatusError("falta la fecha del acto")
            if self.date_precision != "dia":
                raise InvalidLegalStatusError("la fecha con precisión de mes solo vale en el BOPM")
            if self.kind == "clasificacion" and self.scope.kind == "sin_tramo_asignado":
                raise InvalidLegalStatusError(
                    "una clasificación no admite el alcance sin_tramo_asignado"
                )
        elif self.kind in WIDTH_ORDER_ACT_KINDS:
            what = "una clasificación" if self.kind == "clasificacion" else "una anulación"
            if not BOE_IDENTIFIER_RE.fullmatch(self.disposition_id):
                raise InvalidLegalStatusError(f"{what} cita una orden BOE-A-AAAA-N")
            if self.act_date is not None or self.date_precision != "dia":
                raise InvalidLegalStatusError(f"{what} no lleva fecha: la da su orden")
            if self.scope.kind == "sin_tramo_asignado":
                raise InvalidLegalStatusError(f"{what} no admite el alcance sin_tramo_asignado")
        else:
            if bulletin_of(self.disposition_id) is None:
                raise InvalidLegalStatusError("disposicion no cumple el formato de su boletín")
            if not isinstance(self.act_date, date):
                raise InvalidLegalStatusError("falta la fecha del acto")
            if self.date_precision == "mes" and self.act_date.day != 1:
                raise InvalidLegalStatusError("una fecha con precisión de mes es el día 1")
        if self.section_description is not None:
            problem = section_description_problem(self.section_description)
            if problem is not None:
                raise InvalidLegalStatusError(f"tramo_descrito {problem}")

    @property
    def origin(self) -> DispositionOrigin | None:
        """Origen de la disposición que cita, por la forma de su identificador."""
        return disposition_origin(self.disposition_id)

    @property
    def cites_width_order(self) -> bool:
        """Una clasificación (o anulación de clasificación, ADR 0139) que cita una orden del
        BOE de `anchuras.json`."""
        return self.kind in WIDTH_ORDER_ACT_KINDS and self.origin == "boletin"


def _check_landmarking(acts: Sequence[CuratedLegalAct], section_count: int) -> None:
    approved = [a for a in acts if a.kind == "deslinde_aprobado"]
    for position, act in enumerate(acts, start=1):
        if act.kind != "amojonamiento" or act.origin == "bocm_historico":
            continue  # el del BOCM histórico es una cita del boletín, sin deslinde previo
        assert act.act_date is not None
        earlier = [a for a in approved if a.act_date is not None and a.act_date <= act.act_date]
        if act.scope.kind == "sin_tramo_asignado":
            covered = bool(earlier)
        else:
            reached: set[int] = set()
            for survey in earlier:
                reached |= survey.scope.section_set(section_count)
            covered = act.scope.section_set(section_count) <= reached
        if not covered:
            raise InvalidLegalStatusError(
                f"acto {position}: amojonamiento sin un deslinde aprobado de fecha igual o "
                "anterior que alcance todos sus tramos"
            )


@dataclass(frozen=True)
class CuratedTrailLegalStatus:
    """Una vía del fichero: nombre como en la disposición, número de tramos de la vía en la
    IDEM (1 = sin sufijo de tramo) y sus actos, en el orden del fichero."""

    name: str
    section_count: int
    acts: tuple[CuratedLegalAct, ...]

    def __post_init__(self) -> None:
        problem = trail_name_problem(self.name)
        if problem is not None:
            raise InvalidLegalStatusError(f"nombre {problem}")
        if (
            isinstance(self.section_count, bool)
            or not isinstance(self.section_count, int)
            or self.section_count < 1
        ):
            raise InvalidLegalStatusError("numero_tramos debe ser un entero mayor que 0")
        if not self.acts:
            raise InvalidLegalStatusError("la vía necesita al menos un acto")
        seen: set[tuple[str, str, ScopeKind, tuple[int, ...]]] = set()
        for position, act in enumerate(self.acts, start=1):
            if act.scope.kind == "tramos":
                if self.section_count < 2:
                    raise InvalidLegalStatusError(
                        f"acto {position}: alcance por tramos en una vía de un solo tramo"
                    )
                if act.scope.sections[-1] > self.section_count:
                    raise InvalidLegalStatusError(
                        f"acto {position}: un tramo del alcance pasa de numero_tramos"
                    )
            key = (act.kind, act.disposition_id, act.scope.kind, act.scope.sections)
            if key in seen:
                raise InvalidLegalStatusError(f"acto {position}: acto repetido")
            seen.add(key)
        _check_landmarking(self.acts, self.section_count)


@dataclass(frozen=True)
class LegalStatusCatalog:
    """Dato curado de un municipio: sus disposiciones (cada una citada por algún acto que no
    es una clasificación del BOE de `anchuras.json`) y sus vías (nombres normalizados
    únicos: CA6)."""

    municipality_code: str
    dispositions: tuple[Disposition, ...]
    trails: tuple[CuratedTrailLegalStatus, ...]

    def __post_init__(self) -> None:
        _check_municipality(self.municipality_code)
        if not self.trails:
            raise InvalidLegalStatusError("el catálogo necesita al menos una vía")
        by_id: dict[str, Disposition] = {}
        for position, declared in enumerate(self.dispositions, start=1):
            if declared.identifier in by_id:
                raise InvalidLegalStatusError(f"disposición {position}: id repetido")
            by_id[declared.identifier] = declared
        cited: set[str] = set()
        names: set[str] = set()
        for trail_position, trail in enumerate(self.trails, start=1):
            normalized = normalize_trail_name(trail.name)
            if normalized in names:
                raise InvalidLegalStatusError(
                    f"vía {trail_position}: dos vías con el mismo nombre normalizado"
                )
            names.add(normalized)
            for act_position, act in enumerate(trail.acts, start=1):
                if act.cites_width_order:
                    continue
                where = f"vía {trail_position}, acto {act_position}"
                disposition = by_id.get(act.disposition_id)
                if disposition is None:
                    raise InvalidLegalStatusError(
                        f"{where}: disposicion no está declarada en disposiciones"
                    )
                cited.add(act.disposition_id)
                if isinstance(disposition, HistoricDisposition):
                    if disposition.finding_act != HISTORIC_FINDING_ACT[act.kind]:
                        raise InvalidLegalStatusError(
                            f"{where}: el tipo de acto no casa con el acto del hallazgo citado"
                        )
                    continue
                assert act.act_date is not None
                if isinstance(disposition, InventoryDisposition):
                    if act.act_date > disposition.extracted_on:
                        raise InvalidLegalStatusError(
                            f"{where}: la fecha del acto es posterior a la de extracción"
                        )
                    continue
                if act.date_precision == "mes":
                    if disposition.bulletin != "BOPM":
                        raise InvalidLegalStatusError(
                            f"{where}: la fecha con precisión de mes solo vale en el BOPM"
                        )
                    late = (act.act_date.year, act.act_date.month) > (
                        disposition.published_on.year,
                        disposition.published_on.month,
                    )
                else:
                    late = act.act_date > disposition.published_on
                if late:
                    raise InvalidLegalStatusError(
                        f"{where}: la fecha del acto es posterior a la de publicación"
                    )
        for position, declared in enumerate(self.dispositions, start=1):
            if declared.identifier not in cited:
                raise InvalidLegalStatusError(f"disposición {position}: ningún acto la cita")


@dataclass(frozen=True)
class LegalAct:
    """Acto resuelto. En una clasificación de boletín, fecha y URL son las de su orden de
    `anchuras.json` y `published_on` es None. Un acto de inventario (ADR 0113) lleva
    `origin == "inventario_comunidad"`, `bulletin`, `published_on` y `page` None, y la URL
    de la hoja. `annuls` (ADR 0139) solo en `clasificacion_anulada_sentencia`: el
    identificador de la orden cuya clasificación anula."""

    kind: LegalActKind
    act_date: date
    date_precision: DatePrecision
    scope: ActScope
    identifier: str
    bulletin: Bulletin | None
    url: str
    published_on: date | None
    page: int | None
    section_description: str | None
    provenance: Provenance
    """La de la `BulletinDisposition`, la de la orden de `anchuras.json` en una
    clasificación de boletín o la de la `InventoryDisposition` (#399: va al bloque
    `estado_juridico` del `.procedencia.json`)."""
    origin: DispositionOrigin = "boletin"
    annuls: str | None = None

    def __post_init__(self) -> None:
        if self.origin not in DISPOSITION_ORIGINS:
            raise InvalidLegalStatusError("origen de la disposición no reconocido")
        if (self.kind == "clasificacion_anulada_sentencia") != (self.annuls is not None):
            raise InvalidLegalStatusError(
                "annuls es obligatorio en clasificacion_anulada_sentencia y solo vale ahí"
            )
        if (self.origin != "inventario_comunidad") != (self.bulletin is not None):
            raise InvalidLegalStatusError("solo un acto de boletín lleva boletín")
        if self.origin == "bocm_historico":
            if self.kind not in HISTORIC_ACT_KINDS:
                raise InvalidLegalStatusError(
                    "un acto del BOCM histórico solo puede ser referencia_clasificacion o "
                    "amojonamiento"
                )
            if self.bulletin != "BOCM" or self.published_on is None or self.page is None:
                raise InvalidLegalStatusError(
                    "un acto del BOCM histórico lleva boletín BOCM, fecha de publicación y página"
                )
            if not HISTORIC_IDENTIFIER_RE.fullmatch(self.identifier):
                raise InvalidLegalStatusError("identifier no cumple ^bh-NNN$")
        elif self.origin == "inventario_comunidad":
            if self.published_on is not None or self.page is not None:
                raise InvalidLegalStatusError(
                    "un acto de inventario no lleva fecha de publicación ni página"
                )
            if self.kind not in INVENTORY_ACT_KINDS:
                raise InvalidLegalStatusError(
                    "un acto de inventario solo puede ser clasificacion, deslinde_aprobado o "
                    "amojonamiento"
                )
            if inventory_edition(self.identifier) is None:
                raise InvalidLegalStatusError("identifier no cumple ^INVENTARIO-VP-CM-AAAA-MM$")

    def sort_key(self) -> tuple[date, int, str]:
        return (self.act_date, LEGAL_ACT_KINDS.index(self.kind), self.identifier)


@dataclass(frozen=True)
class TrailLegalStatus:
    """Vía con sus actos resueltos, ordenados por (fecha, tipo, identificador)."""

    name: str
    section_count: int
    acts: tuple[LegalAct, ...]


def resolve_legal_statuses(
    catalog: LegalStatusCatalog, widths: LegalWidthCatalog | None
) -> tuple[TrailLegalStatus, ...]:
    """Sustituye cada clasificación por su orden de `anchuras.json` (fecha, ficha del BOE).
    Una orden que `anchuras.json` no declara, o sin `anchuras.json`, es un error que nombra
    vía y acto por posición, sin el identificador.

    ADR 0139: una `clasificacion` cita una orden que clasifica; una
    `clasificacion_anulada_sentencia`, una de cumplimiento de sentencia, y exige en la misma
    vía una `clasificacion` de la orden que anula cuyo alcance cubra todos sus tramos."""
    if widths is not None and widths.municipality_code != catalog.municipality_code:
        raise InvalidLegalStatusError("anchuras.json es de otro municipio")
    orders: dict[str, ClassificationOrder] = (
        {} if widths is None else {order.identifier: order for order in widths.orders}
    )
    by_id = {d.identifier: d for d in catalog.dispositions}
    result: list[TrailLegalStatus] = []
    for trail_position, trail in enumerate(catalog.trails, start=1):
        acts: list[LegalAct] = []
        for act_position, act in enumerate(trail.acts, start=1):
            if act.cites_width_order:
                where = f"vía {trail_position}, acto {act_position}"
                order = orders.get(act.disposition_id)
                if order is None:
                    raise InvalidLegalStatusError(
                        f"{where}: la clasificación cita una orden que anchuras.json no declara"
                    )
                if act.kind == "clasificacion" and order.kind not in CLASSIFYING_ORDER_KINDS:
                    raise InvalidLegalStatusError(
                        f"{where}: la clasificación cita una orden que no es de clasificación "
                        "ni de modificación"
                    )
                if act.kind == "clasificacion_anulada_sentencia":
                    if order.kind != "cumplimiento_de_sentencia" or order.annuls is None:
                        raise InvalidLegalStatusError(
                            f"{where}: la anulación cita una orden que no es de cumplimiento "
                            "de sentencia"
                        )
                    _check_annulled_classification(trail, act, order.annuls, where)
                acts.append(
                    LegalAct(
                        kind=act.kind,
                        act_date=order.order_date,
                        date_precision="dia",
                        scope=act.scope,
                        identifier=order.identifier,
                        bulletin="BOE",
                        url=order.record_url,
                        published_on=None,
                        page=None,
                        section_description=act.section_description,
                        provenance=order.provenance,
                        annuls=order.annuls if act.kind != "clasificacion" else None,
                    )
                )
                continue
            disposition = by_id[act.disposition_id]
            if isinstance(disposition, HistoricDisposition):
                acts.append(
                    LegalAct(
                        kind=act.kind,
                        act_date=disposition.published_on,
                        date_precision="dia",
                        scope=act.scope,
                        identifier=disposition.identifier,
                        bulletin="BOCM",
                        url=disposition.url,
                        published_on=disposition.published_on,
                        page=disposition.page,
                        section_description=act.section_description,
                        provenance=disposition.provenance,
                        origin="bocm_historico",
                    )
                )
                continue
            assert act.act_date is not None
            if isinstance(disposition, InventoryDisposition):
                acts.append(
                    LegalAct(
                        kind=act.kind,
                        act_date=act.act_date,
                        date_precision=act.date_precision,
                        scope=act.scope,
                        identifier=disposition.identifier,
                        bulletin=None,
                        url=disposition.url,
                        published_on=None,
                        page=None,
                        section_description=act.section_description,
                        provenance=disposition.provenance,
                        origin="inventario_comunidad",
                    )
                )
                continue
            acts.append(
                LegalAct(
                    kind=act.kind,
                    act_date=act.act_date,
                    date_precision=act.date_precision,
                    scope=act.scope,
                    identifier=disposition.identifier,
                    bulletin=disposition.bulletin,
                    url=disposition.url,
                    published_on=disposition.published_on,
                    page=disposition.page,
                    section_description=act.section_description,
                    provenance=disposition.provenance,
                )
            )
        acts.sort(key=LegalAct.sort_key)
        result.append(TrailLegalStatus(trail.name, trail.section_count, tuple(acts)))
    return tuple(result)


def _check_annulled_classification(
    trail: CuratedTrailLegalStatus, annulment: CuratedLegalAct, annulled_id: str, where: str
) -> None:
    reached: set[int] = set()
    for act in trail.acts:
        if act.kind == "clasificacion" and act.disposition_id == annulled_id:
            reached |= act.scope.section_set(trail.section_count)
    if not reached or not annulment.scope.section_set(trail.section_count) <= reached:
        raise InvalidLegalStatusError(
            f"{where}: la anulación no tiene en la misma vía una clasificación de la orden "
            "anulada que alcance todos sus tramos"
        )


def needs_width_orders(catalog: LegalStatusCatalog) -> bool:
    """Si alguna clasificación cita una orden del BOE de `anchuras.json` (ADR 0113: una
    clasificación de inventario no la necesita)."""
    return any(act.cites_width_order for trail in catalog.trails for act in trail.acts)


def acts_for(status: TrailLegalStatus, section: int | None) -> tuple[LegalAct, ...]:
    """Actos que alcanzan la unidad: los que la cubren y los `sin_tramo_asignado` de la vía."""
    return tuple(
        act
        for act in status.acts
        if act.scope.covers(section) or act.scope.kind == "sin_tramo_asignado"
    )


def legal_state(status: TrailLegalStatus, section: int | None) -> TrailLegalState:
    """Estado de la unidad con la prioridad de CA4. Los actos `sin_tramo_asignado` solo
    cuentan para `deslinde_sin_tramo_asignado` (si son de deslinde) o como antecedente."""
    return _state(acts_for(status, section))


def _state(acts: Sequence[LegalAct]) -> TrailLegalState:
    assigned = [a for a in acts if a.scope.kind != "sin_tramo_asignado"]
    unassigned = [a for a in acts if a.scope.kind == "sin_tramo_asignado"]
    if any(a.kind == "deslinde_aprobado" for a in assigned):
        return "deslindada"
    if any(a.kind in SURVEY_KINDS for a in unassigned):
        return "deslinde_sin_tramo_asignado"
    if any(a.kind in _IN_PROGRESS_KINDS for a in assigned):
        return "deslinde_en_tramitacion"
    annulled = {a.annuls for a in assigned if a.kind == "clasificacion_anulada_sentencia"}
    if any(a.kind == "clasificacion" and a.identifier not in annulled for a in assigned):
        return "clasificada_sin_deslinde_localizado"
    if annulled:
        return "sin_clasificacion_vigente_localizada"
    if any(a.kind == "antecedente_acuerdo_municipal" for a in acts):
        return "antecedente_sin_deslinde_aprobado"
    if any(a.kind == "referencia_clasificacion" for a in assigned):
        return "referencia_clasificacion_bocm"
    return "sin_datos"


@dataclass(frozen=True)
class LegalStatusUnitRef:
    """Unidad asociable: (vía, tramo), o (vía, None) si la vía tiene un solo tramo."""

    name: str
    section: int | None

    def sort_key(self) -> tuple[str, int]:
        return (self.name, self.section or 0)


@dataclass(frozen=True)
class LegalStatusMatch:
    """Resultado de un tramo de la IDEM. `unit` y `acts` solo si `casada`; `reason` (una
    de las `REASON_*`) solo si `sin_casar`. `state` es `sin_datos` salvo en `casada`."""

    trail_code: str
    idem_name: str
    trail_type: str
    section: int | None
    outcome: AssociationOutcome
    state: TrailLegalState
    reason: str | None = None
    unit: LegalStatusUnitRef | None = None
    acts: tuple[LegalAct, ...] = ()


@dataclass(frozen=True)
class MunicipalLegalStatusReport:
    """Asociación de un municipio: un resultado por tramo de la IDEM del mismo `CD_MUNI`
    (por `trail_code`), las unidades huérfanas y cuántos tramos de otro `CD_MUNI` tienen
    pieza en el término (no se asocian)."""

    municipality_code: str
    municipality_name: str
    has_file: bool
    matches: tuple[LegalStatusMatch, ...]
    orphans: tuple[LegalStatusUnitRef, ...]
    other_municipality_trails: int

    def count(self, outcome: AssociationOutcome) -> int:
        return sum(1 for match in self.matches if match.outcome == outcome)

    def count_state(self, state: TrailLegalState) -> int:
        return sum(1 for match in self.matches if match.state == state)


def _units(
    statuses: Sequence[TrailLegalStatus],
) -> dict[tuple[str, int | None], tuple[LegalStatusUnitRef, TrailLegalStatus]]:
    units: dict[tuple[str, int | None], tuple[LegalStatusUnitRef, TrailLegalStatus]] = {}
    for status in statuses:
        normalized = normalize_trail_name(status.name)
        sections: list[int | None] = (
            [None] if status.section_count == 1 else list(range(1, status.section_count + 1))
        )
        for section in sections:
            key = (normalized, section)
            assert key not in units, "nombres normalizados únicos (CA6)"
            units[key] = (LegalStatusUnitRef(status.name, section), status)
    return units


def _associate(
    trail_code: str,
    idem_name: str,
    trail_type: str,
    statuses: tuple[TrailLegalStatus, ...] | None,
    units: dict[tuple[str, int | None], tuple[LegalStatusUnitRef, TrailLegalStatus]],
) -> LegalStatusMatch:
    base, section, conflict = split_idem_section(idem_name, trail_code)

    def match(
        outcome: AssociationOutcome,
        state: TrailLegalState = "sin_datos",
        *,
        reason: str | None = None,
        unit: LegalStatusUnitRef | None = None,
        acts: tuple[LegalAct, ...] = (),
    ) -> LegalStatusMatch:
        return LegalStatusMatch(
            trail_code=trail_code,
            idem_name=idem_name,
            trail_type=trail_type,
            section=section,
            outcome=outcome,
            state=state,
            reason=reason,
            unit=unit,
            acts=acts,
        )

    if statuses is None:
        return match("sin_casar", reason=REASON_NO_FILE)
    if livestock_trail_role(trail_type, trail_code) == "anejo":
        return match("sin_casar", reason=REASON_ANEJO)
    if conflict:
        return match("sin_casar", reason=REASON_TRAMO_CONFLICT)
    found = units.get((normalize_trail_name(base), section))
    if found is None:
        return match("sin_casar", reason=REASON_NO_MATCH)
    unit, status = found
    reached = acts_for(status, section)
    return match("casada", _state(reached), unit=unit, acts=reached)


def associate_trail_legal_status(
    trail_code: str,
    idem_name: str,
    trail_type: str,
    statuses: tuple[TrailLegalStatus, ...] | None,
) -> LegalStatusMatch:
    """Pasos 2–5 de `associate_legal_statuses` para un tramo (sin huérfanas) — #399.

    `statuses` es el dato curado ya resuelto del municipio del tramo (`CD_MUNI`), o None
    si no hay fichero. Propaga `UnknownLivestockTrailTypeError` con fichero."""
    return _associate(
        trail_code,
        idem_name,
        trail_type,
        statuses,
        _units(statuses) if statuses is not None else {},
    )


def associate_legal_statuses(
    municipality_code: str,
    trails: Sequence[LivestockTrail],
    statuses: tuple[TrailLegalStatus, ...] | None,
) -> tuple[tuple[LegalStatusMatch, ...], tuple[LegalStatusUnitRef, ...]]:
    """Asocia cada tramo de la IDEM del municipio con el estado jurídico curado.

    1. Solo los tramos con `municipality_code` igual, sin repetir `trail_code`, por código.
    2. Sin fichero, todos `sin_casar` con `REASON_NO_FILE`, sin clasificar el tipo y sin
       huérfanas.
    3. Con fichero, un anejo sale `sin_casar` con `REASON_ANEJO`; un `DS_TIPO` desconocido
       propaga `UnknownLivestockTrailTypeError`.
    4. Tramo contradictorio entre nombre y `CD_VP`: `sin_casar` con `REASON_TRAMO_CONFLICT`.
    5. Clave exacta (nombre normalizado, tramo): sin unidad → `sin_casar` con
       `REASON_NO_MATCH`; con unidad → `casada` con su estado y sus actos.
    6. Huérfanas: unidades del fichero que ningún tramo casa."""
    _check_municipality(municipality_code)
    own: dict[str, LivestockTrail] = {}
    for trail in trails:
        if trail.municipality_code == municipality_code and trail.trail_code not in own:
            own[trail.trail_code] = trail
    ordered = [own[code] for code in sorted(own)]

    units = _units(statuses) if statuses is not None else {}
    results = tuple(
        _associate(trail.trail_code, trail.name, trail.trail_type, statuses, units)
        for trail in ordered
    )
    if statuses is None:
        return results, ()
    used = {match.unit for match in results if match.unit is not None}
    orphans = tuple(
        sorted(
            (unit for unit, _ in units.values() if unit not in used),
            key=LegalStatusUnitRef.sort_key,
        )
    )
    return results, orphans


def format_act_date(act_date: date, precision: DatePrecision) -> str:
    """«8 de marzo de 2013», o «febrero de 1913» con precisión de mes."""
    month = _MONTHS[act_date.month - 1]
    if precision == "mes":
        return f"{month} de {act_date.year}"
    return f"{act_date.day} de {month} de {act_date.year}"


def _on(act: LegalAct) -> str:
    """«el 8 de marzo de 2013», o «en febrero de 1913» con precisión de mes."""
    preposition = "en" if act.date_precision == "mes" else "el"
    return f"{preposition} {format_act_date(act.act_date, act.date_precision)}"


def cite_disposition(act: LegalAct) -> str:
    """«BOCM-20130417-22», «BOE-A-1969-49149», «BOPM de 31 de mayo de 1913, p. 3» o, en un
    acto de inventario, «inventario de la Comunidad de Madrid, datos a mayo de 2026»."""
    if act.origin == "inventario_comunidad":
        edition = inventory_edition(act.identifier)
        assert edition is not None
        return f"inventario de la Comunidad de Madrid, datos a {format_edition(*edition)}"
    if act.origin == "bocm_historico":
        assert act.published_on is not None and act.page is not None
        return f"BOCM de {format_act_date(act.published_on, 'dia')}, p. {act.page}"
    if act.bulletin == "BOPM":
        assert act.published_on is not None and act.page is not None
        return f"BOPM de {format_act_date(act.published_on, 'dia')}, p. {act.page}"
    return act.identifier


def cite_legal_act(act: LegalAct) -> str:
    """Línea de un acto para la CLI: tipo, fecha, cita, URL y, si lo hay, el tramo descrito."""
    line = f"{ACT_LABELS[act.kind]} {_on(act)} ({cite_disposition(act)}) {act.url}"
    if act.section_description is not None:
        line += f" tramo descrito: «{act.section_description}»"
    return line


def _latest(acts: Sequence[LegalAct], state: TrailLegalState) -> LegalAct:
    if not acts:
        raise InvalidLegalStatusError(f"faltan los actos que cita el estado {state}")
    return max(acts, key=LegalAct.sort_key)


def annulment_acts(acts: Sequence[LegalAct]) -> tuple[LegalAct, LegalAct]:
    """(anulación más reciente con alcance asignado, clasificación que anula) de una unidad
    `sin_clasificacion_vigente_localizada` (ADR 0139)."""
    state: TrailLegalState = "sin_clasificacion_vigente_localizada"
    assigned = [a for a in acts if a.scope.kind != "sin_tramo_asignado"]
    annulment = _latest([a for a in assigned if a.kind == "clasificacion_anulada_sentencia"], state)
    annulled = _latest(
        [a for a in assigned if a.kind == "clasificacion" and a.identifier == annulment.annuls],
        state,
    )
    return annulment, annulled


def describe_legal_status(state: TrailLegalState, acts: Sequence[LegalAct]) -> str:
    """Única fuente de texto de un estado (CA7): textos cerrados e internos (hasta #399),
    siempre con la disposición citada salvo `sin_datos`, y «no localizado» para la ausencia."""
    assigned = [a for a in acts if a.scope.kind != "sin_tramo_asignado"]
    unassigned = [a for a in acts if a.scope.kind == "sin_tramo_asignado"]
    if state == "deslindada":
        approved = sorted(
            (a for a in assigned if a.kind == "deslinde_aprobado"), key=LegalAct.sort_key
        )
        if not approved:
            raise InvalidLegalStatusError(f"faltan los actos que cita el estado {state}")
        return "; ".join(f"deslinde aprobado {_on(a)} ({cite_disposition(a)})" for a in approved)
    if state == "deslinde_sin_tramo_asignado":
        act = _latest([a for a in unassigned if a.kind in SURVEY_KINDS], state)
        return (
            "deslinde de una parte de la vía, sin tramo asignado en el dato curado: "
            f"{ACT_LABELS[act.kind]} {_on(act)} ({cite_disposition(act)}); "
            "no localizado en qué tramo"
        )
    if state == "deslinde_en_tramitacion":
        act = _latest([a for a in assigned if a.kind in _IN_PROGRESS_KINDS], state)
        return (
            f"deslinde en tramitación: {ACT_LABELS[act.kind]} {_on(act)} "
            f"({cite_disposition(act)}); aprobación no localizada en las fuentes consultadas"
        )
    if state == "clasificada_sin_deslinde_localizado":
        act = _latest([a for a in assigned if a.kind == "clasificacion"], state)
        if act.origin == "inventario_comunidad":
            return (
                f"clasificada el {format_act_date(act.act_date, act.date_precision)} "
                f"({cite_disposition(act)}); deslinde no localizado en las fuentes consultadas"
            )
        return (
            f"clasificada por la orden de {format_act_date(act.act_date, act.date_precision)} "
            f"({cite_disposition(act)}); deslinde no localizado en las fuentes consultadas"
        )
    if state == "sin_clasificacion_vigente_localizada":
        annulment, annulled = annulment_acts(acts)
        return (
            "clasificación anulada por sentencia: la orden de "
            f"{format_act_date(annulment.act_date, annulment.date_precision)} "
            f"({cite_disposition(annulment)}) anula la clasificación de la orden de "
            f"{format_act_date(annulled.act_date, annulled.date_precision)} "
            f"({cite_disposition(annulled)}); clasificación vigente no localizada en las "
            "fuentes consultadas"
        )
    if state == "antecedente_sin_deslinde_aprobado":
        act = _latest([a for a in acts if a.kind == "antecedente_acuerdo_municipal"], state)
        return (
            "antecedente: acuerdo municipal de deslinde de "
            f"{format_act_date(act.act_date, act.date_precision)} ({cite_disposition(act)}); "
            "deslinde aprobado no localizado en las fuentes consultadas"
        )
    if state == "referencia_clasificacion_bocm":
        act = _latest([a for a in assigned if a.kind == "referencia_clasificacion"], state)
        return (
            "consta en el BOCM una referencia a una orden de clasificación "
            f"({cite_disposition(act)}); la orden no se ha leído; el boletín solo anuncia el acto"
        )
    if state == "sin_datos":
        return (
            "sin datos de estado jurídico en el dato curado; no localizado en las fuentes "
            "consultadas"
        )
    raise InvalidLegalStatusError("estado no reconocido")

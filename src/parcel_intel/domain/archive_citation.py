"""Citas de archivo de PARES (Mesta, Chancillería, Ensenada) — historia #623, ADR 0112.

El sistema solo **cita** fichas de archivo: archivo, signatura, URL persistente de la ficha
(o, en el Catastro de Ensenada, la URL del micrositio y el número de localidad) y la fecha
de consulta, con la fórmula del portal (preguntas frecuentes de PARES, pregunta 9):

    MINISTERIO DE CULTURA, <nombre completo del archivo>, <signatura>.
    Disponible en: <URL> [consulta: dd/mm/aaaa]

Nunca títulos, descripciones, transcripciones ni imágenes: el `tema` sale de una lista
cerrada y la `signatura` tiene una forma cerrada por fondo (`SIGNATURE_PATTERNS`). Toda
cadena pasa por `archive_text_problem` (referencia catastral, localizador, DNI/NIE/NIF,
correo, sociedad). Los mensajes de error nombran el campo y el motivo, nunca el valor.
Solo stdlib y `domain`; puro y determinista.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Literal, get_args

from parcel_intel.domain.evidence_package import TAX_ID_RE
from parcel_intel.domain.municipality import HITO_MUNICIPALITY_CODES
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE

ArchiveFund = Literal["mesta", "chancilleria", "ensenada"]
ARCHIVE_FUNDS: tuple[ArchiveFund, ...] = get_args(ArchiveFund)
"""Fondos admitidos; también el orden de impresión."""

ArchiveCode = Literal["AHN", "ARCHV", "AGS"]
ARCHIVE_CODES: tuple[ArchiveCode, ...] = get_args(ArchiveCode)

ARCHIVE_OF_FUND: Mapping[ArchiveFund, ArchiveCode] = MappingProxyType(
    {"mesta": "AHN", "chancilleria": "ARCHV", "ensenada": "AGS"}
)
ARCHIVE_NAMES: Mapping[ArchiveCode, str] = MappingProxyType(
    {
        "AHN": "Archivo Histórico Nacional",
        "ARCHV": "Archivo de la Real Chancillería de Valladolid",
        "AGS": "Archivo General de Simancas",
    }
)

ArchiveTheme = Literal[
    "deslinde_amojonamiento",
    "clasificacion",
    "paso_ganados",
    "pastos",
    "roturaciones",
    "limites_terminos",
    "respuestas_generales",
    "otro_territorial",
]
ARCHIVE_THEMES: tuple[ArchiveTheme, ...] = get_args(ArchiveTheme)

ArchiveObservation = Literal["ficha_contradictoria", "misma_unidad_en_otro_fondo", "sin_cotejar"]
ARCHIVE_OBSERVATIONS: tuple[ArchiveObservation, ...] = get_args(ArchiveObservation)

PARES_SOURCE = "PARES (Portal de Archivos Españoles), Ministerio de Cultura"
PARES_LICENCE = (
    "Reutilización conforme a los artículos 7 y 8 del Real Decreto 1495/2011 "
    "(aviso legal de PARES); Origen de los datos: Ministerio de Cultura"
)
CITATION_PREFIX = "MINISTERIO DE CULTURA"
DESCRIPTION_URL_PREFIX = "https://pares.cultura.gob.es/ParesBusquedas20/catalogo/description/"
ENSENADA_URL = "https://pares.cultura.gob.es/catastro/"

_ENSENADA_SIGNATURE_RE = re.compile(r"AGS_CE_RG_L[0-9]{3,4}_([0-9]{4}) a ([0-9]{4})")

SIGNATURE_PATTERNS: Mapping[ArchiveFund, tuple[re.Pattern[str], ...]] = MappingProxyType(
    {
        "mesta": (
            re.compile(r"DIVERSOS-MESTA,[0-9]{1,5},(?:N\.[0-9]{1,4}[a-z]?|Exp\.[0-9]{1,4})"),
            re.compile(r"CONSEJOS,[0-9]{1,6},Exp\.[0-9]{1,4}"),
        ),
        "chancilleria": (
            re.compile(r"REGISTRO DE EJECUTORIAS,CAJA [0-9]{1,5},[0-9]{1,4}"),
            re.compile(r"PERGAMINOS,CARPETA,[0-9]{1,4},[0-9]{1,4}"),
            re.compile(
                r"PL CIVILES,[A-ZÁÉÍÓÚÑ]+(?: [A-ZÁÉÍÓÚÑ]+){0,3} \((?:F|O)\),"
                r"CAJA [0-9]{1,5},[0-9]{1,4}"
            ),
        ),
        "ensenada": (_ENSENADA_SIGNATURE_RE,),
    }
)
"""Formas cerradas de la signatura por fondo (`fullmatch`). En Ensenada, la segunda imagen
del rango no puede ser menor que la primera. Añadir una forma exige enmendar el ADR 0112."""

_ID_RE = re.compile(r"[1-9][0-9]{0,9}")
_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_DOCUMENT_DATE_RE = re.compile(
    r"(?P<y>[0-9]{4})(?:-(?P<m>[0-9]{2})(?:-(?P<d>[0-9]{2}))?)?|(?P<a>[0-9]{4})-(?P<b>[0-9]{4})"
)
NO_DATE = "sin_fecha"

_EMAIL_RE = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
_COMPANY_RE = re.compile(r"(?<![\w.])(?:S\.L\.U\.|S\.L\.|S\.A\.|SL|SA)(?!\w)")
"""Copiado de `adapters/validation_cases/geometrias_curadas.py` (#540), que no se toca."""


class InvalidArchiveCitationError(ValueError):
    """Una cita o un catálogo no cumple el modelo. Mensaje = campo y motivo; nunca el valor."""


def archive_text_problem(text: str) -> str | None:
    """Barrera común a toda cadena del catálogo. Devuelve qué forma tiene, sin el valor."""
    if CADASTRAL_REFERENCE_RE.search(text) is not None:
        return "contiene una forma de referencia catastral"
    if PARCEL_LOCATOR_RE.search(text) is not None:
        return "contiene un localizador de parcela"
    if TAX_ID_RE.search(text) is not None:
        return "contiene una forma de DNI, NIE o NIF"
    if _EMAIL_RE.search(text) is not None:
        return "contiene un correo"
    if _COMPANY_RE.search(text) is not None:
        return "contiene un nombre de sociedad"
    return None


def signature_problem(fund: ArchiveFund, signature: str) -> str | None:
    """`None` si la signatura tiene una de las formas de su fondo."""
    for pattern in SIGNATURE_PATTERNS[fund]:
        match = pattern.fullmatch(signature)
        if match is None:
            continue
        if pattern is _ENSENADA_SIGNATURE_RE and int(match.group(2)) < int(match.group(1)):
            return "rango de imágenes invertido"
        return None
    return "no tiene la forma de su fondo"


def document_date_problem(text: str, consulted_on: date) -> str | None:
    """`None` si `text` es `AAAA`, `AAAA-MM`, `AAAA-MM-DD`, `AAAA-AAAA` o `sin_fecha`, es una
    fecha posible y ningún año pasa del de la consulta."""
    if text == NO_DATE:
        return None
    match = _DOCUMENT_DATE_RE.fullmatch(text)
    if match is None:
        return "no tiene la forma AAAA, AAAA-MM, AAAA-MM-DD, AAAA-AAAA o sin_fecha"
    if match.group("a") is not None:
        start, end = int(match.group("a")), int(match.group("b"))
        if start < 1 or end < 1:
            return "año imposible"
        if end < start:
            return "rango invertido"
        if end > consulted_on.year:
            return "año posterior al de la consulta"
        return None
    year = int(match.group("y"))
    if year < 1:
        return "año imposible"
    month_text, day_text = match.group("m"), match.group("d")
    if month_text is not None:
        month = int(month_text)
        if not 1 <= month <= 12:
            return "mes imposible"
        if day_text is not None:
            try:
                date(year, month, int(day_text))
            except ValueError:
                return "día imposible"
    if year > consulted_on.year:
        return "año posterior al de la consulta"
    return None


@dataclass(frozen=True)
class ArchiveCitation:
    """Una ficha de archivo citada. Solo los campos de la cita: sin título ni texto libre."""

    fund: ArchiveFund
    archive: ArchiveCode
    signature: str
    record_id: str | None
    locality: str | None
    url: str
    document_date: str
    theme: ArchiveTheme
    municipalities: tuple[str, ...]
    observations: tuple[ArchiveObservation, ...]
    consulted_on: date
    licence: str

    def __post_init__(self) -> None:
        if self.fund not in ARCHIVE_FUNDS:
            raise InvalidArchiveCitationError("fondo: valor no reconocido")
        if self.archive not in ARCHIVE_CODES:
            raise InvalidArchiveCitationError("archivo: valor no reconocido")
        if ARCHIVE_OF_FUND[self.fund] != self.archive:
            raise InvalidArchiveCitationError("archivo: no es el de su fondo")
        if self.theme not in ARCHIVE_THEMES:
            raise InvalidArchiveCitationError("tema: valor no reconocido")
        if (self.fund == "ensenada") != (self.theme == "respuestas_generales"):
            raise InvalidArchiveCitationError(
                "tema: el de las Respuestas Generales va con el fondo de Ensenada, y solo con él"
            )
        problem = archive_text_problem(self.signature) or signature_problem(
            self.fund, self.signature
        )
        if problem is not None:
            raise InvalidArchiveCitationError(f"signatura: {problem}")
        self._check_link()
        problem = document_date_problem(self.document_date, self.consulted_on)
        if problem is not None:
            raise InvalidArchiveCitationError(f"fecha_documento: {problem}")
        self._check_municipalities()
        if any(item not in ARCHIVE_OBSERVATIONS for item in self.observations):
            raise InvalidArchiveCitationError("observaciones: valor no reconocido")
        if len(set(self.observations)) != len(self.observations):
            raise InvalidArchiveCitationError("observaciones: valor repetido")
        if self.observations != tuple(o for o in ARCHIVE_OBSERVATIONS if o in self.observations):
            raise InvalidArchiveCitationError("observaciones: fuera del orden de la lista cerrada")
        if self.licence != PARES_LICENCE:
            raise InvalidArchiveCitationError("licencia: no es la de PARES")

    def _check_link(self) -> None:
        if self.fund == "ensenada":
            if self.record_id is not None:
                raise InvalidArchiveCitationError("id_ficha: no se admite en ensenada")
            if self.locality is None or _ID_RE.fullmatch(self.locality) is None:
                raise InvalidArchiveCitationError("localidad: debe ser un número")
            if self.url != ENSENADA_URL:
                raise InvalidArchiveCitationError("url: no es la del micrositio de Ensenada")
            return
        if self.locality is not None:
            raise InvalidArchiveCitationError("localidad: solo se admite en ensenada")
        if self.record_id is None or _ID_RE.fullmatch(self.record_id) is None:
            raise InvalidArchiveCitationError("id_ficha: debe ser un número")
        if self.url != DESCRIPTION_URL_PREFIX + self.record_id:
            raise InvalidArchiveCitationError("url: no es la URL persistente de la ficha")

    def _check_municipalities(self) -> None:
        codes = self.municipalities
        if not codes:
            raise InvalidArchiveCitationError("municipios: no puede ir vacía")
        if any(_MUNICIPALITY_RE.fullmatch(code) is None for code in codes):
            raise InvalidArchiveCitationError("municipios: cada código INE tiene 5 dígitos")
        if any(code not in HITO_MUNICIPALITY_CODES for code in codes):
            raise InvalidArchiveCitationError("municipios: código fuera del ámbito")
        if len(set(codes)) != len(codes):
            raise InvalidArchiveCitationError("municipios: código repetido")
        if list(codes) != sorted(codes):
            raise InvalidArchiveCitationError("municipios: deben ir ordenados")

    @property
    def key(self) -> tuple[ArchiveFund, str]:
        """(fondo, id de la ficha o número de localidad): identidad de la ficha."""
        identifier = self.record_id if self.record_id is not None else self.locality
        assert identifier is not None  # garantizado por __post_init__
        return (self.fund, identifier)


@dataclass(frozen=True)
class ArchiveCatalog:
    """Catálogo de citas de un municipio, en el orden del fichero."""

    municipality_code: str
    citations: tuple[ArchiveCitation, ...]

    def __post_init__(self) -> None:
        if self.municipality_code not in HITO_MUNICIPALITY_CODES:
            raise InvalidArchiveCitationError("municipio: fuera del ámbito")
        keys: dict[tuple[ArchiveFund, str], int] = {}
        signatures: dict[tuple[ArchiveFund, str], int] = {}
        for position, citation in enumerate(self.citations, 1):
            where = f"ficha {position}"
            if self.municipality_code not in citation.municipalities:
                raise InvalidArchiveCitationError(
                    f"{where}: municipios: no incluye el municipio del fichero"
                )
            field = "localidad" if citation.fund == "ensenada" else "id_ficha"
            if citation.key in keys:
                raise InvalidArchiveCitationError(
                    f"{where}: {field}: repetido en el mismo fondo (ficha {keys[citation.key]})"
                )
            keys[citation.key] = position
            signature_key = (citation.fund, citation.signature)
            if signature_key in signatures:
                raise InvalidArchiveCitationError(
                    f"{where}: signatura: repetida en el mismo fondo "
                    f"(ficha {signatures[signature_key]})"
                )
            signatures[signature_key] = position

    def by_fund(self) -> Mapping[ArchiveFund, tuple[ArchiveCitation, ...]]:
        """Las citas agrupadas por fondo, en el orden de `ARCHIVE_FUNDS` y, dentro, del fichero."""
        return MappingProxyType(
            {fund: tuple(c for c in self.citations if c.fund == fund) for fund in ARCHIVE_FUNDS}
        )


def format_archive_citation(citation: ArchiveCitation) -> str:
    """La cita con la fórmula del portal; solo campos de la entidad y constantes."""
    consulted = citation.consulted_on.strftime("%d/%m/%Y")
    link = citation.url
    if citation.fund == "ensenada":
        link = f"{ENSENADA_URL} (localidad {citation.locality})"
    return (
        f"{CITATION_PREFIX}, {ARCHIVE_NAMES[citation.archive]}, {citation.signature}. "
        f"Disponible en: {link} [consulta: {consulted}]"
    )


_SHARED_FIELDS: tuple[tuple[str, str], ...] = (
    ("archivo", "archive"),
    ("signatura", "signature"),
    ("url", "url"),
    ("fecha_documento", "document_date"),
    ("tema", "theme"),
    ("municipios", "municipalities"),
)


def shared_citation_problems(catalogs: Mapping[str, ArchiveCatalog]) -> tuple[str, ...]:
    """Coherencia de las fichas compartidas entre los catálogos presentes (CA12).

    Por cada cita con dos o más municipios y cada otro municipio suyo presente en
    `catalogs`: `INCOHERENCIA <ine> ficha <k> ↔ <ine2>: falta` o `: <campo>`. Sin valores.
    `consultado` y `observaciones` pueden diferir. Orden (ine, posición, ine2)."""
    problems: list[str] = []
    for code in sorted(catalogs):
        for position, citation in enumerate(catalogs[code].citations, 1):
            for other in citation.municipalities:
                if other == code or other not in catalogs:
                    continue
                prefix = f"INCOHERENCIA {code} ficha {position} ↔ {other}"
                twin = next((c for c in catalogs[other].citations if c.key == citation.key), None)
                if twin is None:
                    problems.append(f"{prefix}: falta")
                    continue
                problems.extend(
                    f"{prefix}: {name}"
                    for name, attribute in _SHARED_FIELDS
                    if getattr(citation, attribute) != getattr(twin, attribute)
                )
    return tuple(problems)

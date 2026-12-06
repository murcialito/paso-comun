"""Citas documentales de la Gazeta de Madrid / BOE histórico — historia #620.

Un documento histórico es una **cita**: identificador del BOE, título del listado, fecha,
número de boletín, páginas, URL del PDF y su huella sha256, fecha de consulta y licencia.
Su `lectura` dice si una persona lo leyó sobre la imagen (los PDF son escaneos sin capa de
texto), quién, cuándo, una cita breve (≤ 300 caracteres) y qué municipios del ámbito
menciona. Un documento sin leer no lleva ni cita ni municipios: «no leído» nunca equivale
a «no dice nada». Ningún texto largo, nombre de persona ni propietario.

Toda cadena pasa por `archive_text_problem` (referencia catastral, localizador,
DNI/NIE/NIF, correo, sociedad). Los mensajes nombran el campo y el motivo, nunca el valor.
Solo stdlib y `domain`; puro y determinista.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Literal, get_args

from parcel_intel.domain.archive_citation import archive_text_problem
from parcel_intel.domain.municipality import HITO_MUNICIPALITY_CODES
from parcel_intel.domain.normative_citation import BOE_REUSE_LICENSE

ReadingState = Literal["leido", "no_legible", "no_leido"]
READING_STATES: tuple[ReadingState, ...] = get_args(ReadingState)

HISTORICAL_DOCUMENT_LICENCE = f"asumido: {BOE_REUSE_LICENSE}"
HISTORICAL_PDF_URL_PREFIX = "https://www.boe.es/datos/pdfs/"

MAX_BRIEF_QUOTE = 300
MAX_LISTING_TITLE = 300
MAX_ID_LENGTH = 60

DOCUMENT_ID_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
BOE_HISTORICAL_ID_RE = re.compile(r"BOE-(?P<series>[AB])-(?P<year>[0-9]{4})-[0-9]+")
_PAGES_RE = re.compile(r"(?P<first>[0-9]{1,5})(?:-(?P<last>[0-9]{1,5}))?")
_PDF_URL_RE = re.compile(
    r"https://www\.boe\.es/datos/pdfs/BOE//(?P<year>[0-9]{4})/(?P<number>[0-9]{1,6})/"
    r"(?P<series>[AB])(?P<first>[0-9]{5})-(?P<last>[0-9]{5})\.pdf"
)
_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_READER_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?")
_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")


class InvalidHistoricalDocumentError(ValueError):
    """Un documento o su lectura no cumple el modelo. Campo y motivo; nunca el valor."""


def _fail(field: str, reason: str) -> InvalidHistoricalDocumentError:
    return InvalidHistoricalDocumentError(f"{field}: {reason}")


def _check_text(field: str, value: str, limit: int) -> None:
    if not value.strip() or value != value.strip():
        raise _fail(field, "no puede ir vacío ni con espacios en los extremos")
    if len(value) > limit:
        raise _fail(field, f"pasa de {limit} caracteres")
    if "\n" in value or "\r" in value:
        raise _fail(field, "no admite saltos de línea")
    problem = archive_text_problem(value)
    if problem is not None:
        raise _fail(field, problem)


@dataclass(frozen=True)
class DocumentReading:
    """Lectura humana de un documento, sobre la imagen del PDF."""

    state: ReadingState
    read_by: str | None
    read_on: date | None
    brief_quote: str | None
    mentions: tuple[str, ...] | None

    def __post_init__(self) -> None:
        if self.state not in READING_STATES:
            raise _fail("estado", "valor no reconocido")
        if self.state == "no_leido":
            if self.read_by is not None or self.read_on is not None:
                raise _fail("leido_por", "un documento no leído no lleva lector ni fecha")
        else:
            if self.read_by is None or _READER_RE.fullmatch(self.read_by) is None:
                raise _fail("leido_por", "debe ser un usuario de GitHub")
            if self.read_on is None:
                raise _fail("leido_en", "es obligatorio si el documento se leyó o se intentó")
        if self.state != "leido":
            if self.brief_quote is not None:
                raise _fail("cita_breve", "solo un documento leído puede llevarla")
            if self.mentions is not None:
                raise _fail("menciona", "solo un documento leído puede llevarlo")
            return
        if self.brief_quote is not None:
            _check_text("cita_breve", self.brief_quote, MAX_BRIEF_QUOTE)
        codes = self.mentions
        if codes is None:
            raise _fail("menciona", "es obligatorio en un documento leído (puede ir vacío)")
        if any(_MUNICIPALITY_RE.fullmatch(code) is None for code in codes):
            raise _fail("menciona", "cada código INE tiene 5 dígitos")
        if any(code not in HITO_MUNICIPALITY_CODES for code in codes):
            raise _fail("menciona", "código fuera del ámbito")
        if len(set(codes)) != len(codes):
            raise _fail("menciona", "código repetido")
        if list(codes) != sorted(codes):
            raise _fail("menciona", "deben ir ordenados")


@dataclass(frozen=True)
class HistoricalDocument:
    """Un documento del BOE histórico citado, con su lectura."""

    id: str
    identifier: str
    listing_title: str
    document_date: date
    bulletin_number: str
    pages: str
    url: str
    pdf_sha256: str
    consulted_on: date
    licence: str
    reading: DocumentReading

    def __post_init__(self) -> None:
        if DOCUMENT_ID_RE.fullmatch(self.id) is None or len(self.id) > MAX_ID_LENGTH:
            raise _fail("id", "debe ser un identificador en minúsculas con guiones")
        id_match = BOE_HISTORICAL_ID_RE.fullmatch(self.identifier)
        if id_match is None:
            raise _fail("identificador", "no tiene la forma BOE-A-AAAA-N o BOE-B-AAAA-N")
        _check_text("titulo_listado", self.listing_title, MAX_LISTING_TITLE)
        if self.consulted_on < self.document_date:
            raise _fail("consultado", "anterior a la fecha del documento")
        if int(id_match.group("year")) != self.document_date.year:
            raise _fail("fecha_documento", "no coincide con el año del identificador")
        url_match = _PDF_URL_RE.fullmatch(self.url)
        if url_match is None:
            raise _fail("url", "no es la de un PDF de https://www.boe.es/datos/pdfs/BOE//")
        if int(url_match.group("year")) != self.document_date.year:
            raise _fail("url", "el año no coincide con la fecha del documento")
        if url_match.group("series") != id_match.group("series"):
            raise _fail("url", "la serie no coincide con el identificador")
        if self.bulletin_number != url_match.group("number") or not self.bulletin_number.isdigit():
            raise _fail("numero_boletin", "no coincide con el de la URL")
        pages_match = _PAGES_RE.fullmatch(self.pages)
        if pages_match is None:
            raise _fail("paginas", "debe ser «N» o «N-M»")
        first = int(pages_match.group("first"))
        last = int(pages_match.group("last") or first)
        if last < first:
            raise _fail("paginas", "rango invertido")
        if (first, last) != (int(url_match.group("first")), int(url_match.group("last"))):
            raise _fail("paginas", "no coinciden con las de la URL")
        if _SHA256_RE.fullmatch(self.pdf_sha256) is None:
            raise _fail("pdf_sha256", "debe ser un SHA-256 de 64 caracteres hexadecimales")
        if self.licence != HISTORICAL_DOCUMENT_LICENCE:
            raise _fail("licencia", "no es la asumida del BOE")


@dataclass(frozen=True)
class HistoricalDocumentCatalog:
    """Los documentos citados, en el orden del fichero."""

    documents: tuple[HistoricalDocument, ...]

    def __post_init__(self) -> None:
        seen: dict[str, dict[str, int]] = {"id": {}, "identificador": {}, "url": {}}
        getters: dict[str, Callable[[HistoricalDocument], str]] = {
            "id": lambda d: d.id,
            "identificador": lambda d: d.identifier,
            "url": lambda d: d.url,
        }
        for position, document in enumerate(self.documents, 1):
            for field, getter in getters.items():
                value = getter(document)
                if value in seen[field]:
                    raise _fail(
                        f"documento {position}",
                        f"{field}: repetido (documento {seen[field][value]})",
                    )
                seen[field][value] = position

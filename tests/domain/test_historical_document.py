"""Entidades de documentos históricos del BOE (historia #620)."""

from dataclasses import replace
from datetime import date
from typing import Any

import pytest

from parcel_intel.domain.historical_document import (
    HISTORICAL_DOCUMENT_LICENCE,
    DocumentReading,
    HistoricalDocument,
    HistoricalDocumentCatalog,
    InvalidHistoricalDocumentError,
)

UNREAD = DocumentReading("no_leido", None, None, None, None)
READ = DocumentReading("leido", "usuario-1", date(2026, 12, 5), "Cita breve.", ("28043",))


def _document(**changes: Any) -> HistoricalDocument:
    base = HistoricalDocument(
        id="doc-uno",
        identifier="BOE-A-1912-7453",
        listing_title="Título del listado",
        document_date=date(1912, 10, 12),
        bulletin_number="286",
        pages="89",
        url="https://www.boe.es/datos/pdfs/BOE//1912/286/A00089-00089.pdf",
        pdf_sha256="a" * 64,
        consulted_on=date(2026, 12, 5),
        licence=HISTORICAL_DOCUMENT_LICENCE,
        reading=UNREAD,
    )
    return replace(base, **changes)


def test_valid_document_and_ranges() -> None:
    assert _document().pages == "89"
    wide = _document(
        identifier="BOE-B-1912-1",
        pages="4291-4303",
        url="https://www.boe.es/datos/pdfs/BOE//1912/286/B04291-04303.pdf",
    )
    assert wide.pages == "4291-4303"


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"id": "Mal Id"}, "id"),
        ({"identifier": "BOE-A-1912"}, "identificador"),
        ({"identifier": "BOE-A-1913-7453"}, "fecha_documento"),
        ({"url": "https://example.org/x.pdf"}, "url"),
        ({"bulletin_number": "287"}, "numero_boletin"),
        ({"pages": "90"}, "paginas"),
        ({"pages": "x"}, "paginas"),
        ({"pdf_sha256": "abc"}, "pdf_sha256"),
        ({"licence": "libre"}, "licencia"),
        ({"consulted_on": date(1900, 1, 1)}, "consultado"),
        ({"listing_title": "x" * 301}, "titulo_listado"),
        ({"listing_title": "Contacto a@b.es"}, "titulo_listado"),
    ],
)
def test_invalid_document_names_field_not_value(changes: dict[str, object], field: str) -> None:
    with pytest.raises(InvalidHistoricalDocumentError) as excinfo:
        _document(**changes)
    assert str(excinfo.value).startswith(field)


def test_url_series_must_match_identifier() -> None:
    with pytest.raises(InvalidHistoricalDocumentError, match="serie"):
        _document(url="https://www.boe.es/datos/pdfs/BOE//1912/286/B00089-00089.pdf")


@pytest.mark.parametrize(
    ("args", "field"),
    [
        (("no_leido", "usuario-1", None, None, None), "leido_por"),
        (("no_leido", None, date(2026, 12, 5), None, None), "leido_por"),
        (("no_leido", None, None, "cita", None), "cita_breve"),
        (("no_leido", None, None, None, ("28043",)), "menciona"),
        (("no_legible", "usuario-1", date(2026, 12, 5), None, ("28043",)), "menciona"),
        (("leido", None, date(2026, 12, 5), None, ()), "leido_por"),
        (("leido", "usuario-1", None, None, ()), "leido_en"),
        (("leido", "usuario-1", date(2026, 12, 5), None, None), "menciona"),
        (("leido", "usuario-1", date(2026, 12, 5), "x" * 301, ()), "cita_breve"),
        (("leido", "usuario-1", date(2026, 12, 5), None, ("28001",)), "menciona"),
        (("leido", "usuario-1", date(2026, 12, 5), None, ("28157", "28043")), "menciona"),
        (("leido", "usuario-1", date(2026, 12, 5), None, ("28043", "28043")), "menciona"),
        (("raro", None, None, None, None), "estado"),
    ],
)
def test_invalid_reading(args: tuple[object, ...], field: str) -> None:
    with pytest.raises(InvalidHistoricalDocumentError) as excinfo:
        DocumentReading(*args)  # type: ignore[arg-type]
    assert str(excinfo.value).startswith(field)


def test_unreadable_is_valid_without_quote_or_mentions() -> None:
    reading = DocumentReading("no_legible", "usuario-1", date(2026, 12, 5), None, None)
    assert reading.mentions is None


def test_read_with_empty_mentions_is_valid() -> None:
    assert DocumentReading("leido", "usuario-1", date(2026, 12, 5), None, ()).mentions == ()


def test_catalog_rejects_repeats() -> None:
    twin = _document(id="doc-dos")
    with pytest.raises(InvalidHistoricalDocumentError, match="identificador: repetido"):
        HistoricalDocumentCatalog((_document(), twin))
    assert HistoricalDocumentCatalog((_document(),)).documents[0].reading == UNREAD


def test_document_reading_is_frozen() -> None:
    with pytest.raises(AttributeError):
        READ.state = "no_leido"  # type: ignore[misc]

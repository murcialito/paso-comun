"""Lectura estricta de `curated/normativa/documentos_historicos.json` — historia #620.

Entrada humana versionada en un repo **público**, bajo la guardia de `curated/**`. Formato
cerrado `documentos_historicos@1`:

    {"formato": "documentos_historicos@1",
     "documentos": [{"id", "identificador", "titulo_listado", "fecha_documento",
                     "numero_boletin", "paginas", "url", "pdf_sha256", "consultado",
                     "licencia", "lectura": {"estado", "leido_por"?, "leido_en"?,
                                             "cita_breve"?, "menciona"?}}]}

Cualquier otra clave, un tipo JSON distinto, una clave JSON repetida, más de 100 000 bytes
o un fichero que no es UTF-8 rechazan el fichero entero. No lee red ni los PDF. Con stdlib
`json`, no pydantic: sus errores repiten el valor (lección de #168). Los mensajes nombran
la posición y el campo; las claves desconocidas se cuentan sin nombrarlas.
"""

import json
from datetime import date
from pathlib import Path

from parcel_intel.domain.archive_citation import archive_text_problem
from parcel_intel.domain.historical_document import (
    READING_STATES,
    DocumentReading,
    HistoricalDocument,
    HistoricalDocumentCatalog,
    InvalidHistoricalDocumentError,
)
from parcel_intel.ports.errors import HistoricalDocumentFileError

FILE_NAME = "documentos_historicos.json"
FORMAT = "documentos_historicos@1"
MAX_BYTES = 100_000

_DOC_TEXT_KEYS = (
    "id",
    "identificador",
    "titulo_listado",
    "fecha_documento",
    "numero_boletin",
    "paginas",
    "url",
    "pdf_sha256",
    "consultado",
    "licencia",
)
_DOC_KEYS = frozenset({*_DOC_TEXT_KEYS, "lectura"})
_READING_KEYS = frozenset({"estado", "leido_por", "leido_en", "cita_breve", "menciona"})


class _Invalid(Exception):
    """Motivo de rechazo, ya sin valores."""


class _DuplicateKey(Exception):
    """Una clave JSON repetida en un mismo objeto."""


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKey
        result[key] = value
    return result


def _object(value: object, where: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise _Invalid(f"{where}: debe ser un objeto JSON")
    return {str(key): item for key, item in value.items()}


def _check_keys(
    data: dict[str, object], required: frozenset[str], allowed: frozenset[str], where: str
) -> None:
    missing = sorted(required - set(data))
    unknown = len(set(data) - allowed)
    if missing or unknown:
        parts = []
        if missing:
            parts.append(f"faltan {', '.join(missing)}")
        if unknown == 1:
            parts.append("1 clave desconocida")
        elif unknown:
            parts.append(f"{unknown} claves desconocidas")
        raise _Invalid(f"{where}: {'; '.join(parts)}")


def _text(data: dict[str, object], key: str, where: str) -> str:
    value = data[key]
    if not isinstance(value, str):
        raise _Invalid(f"{where}: {key}: debe ser texto")
    problem = archive_text_problem(value)
    if problem is not None:
        raise _Invalid(f"{where}: {key}: {problem}")
    return value


def _date(value: str, where: str, field: str) -> date:
    if len(value) != 10:
        raise _Invalid(f"{where}: {field}: debe ser una fecha AAAA-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise _Invalid(f"{where}: {field}: debe ser una fecha AAAA-MM-DD") from exc


def _mentions(data: dict[str, object], here: str) -> tuple[str, ...] | None:
    if "menciona" not in data:
        return None
    items = data["menciona"]
    if not isinstance(items, list) or not all(isinstance(i, str) for i in items):
        raise _Invalid(f"{here}: menciona: debe ser una lista de textos")
    codes = tuple(str(i) for i in items)
    for code in codes:
        problem = archive_text_problem(code)
        if problem is not None:
            raise _Invalid(f"{here}: menciona: {problem}")
    return codes


def _reading(raw: object, where: str) -> DocumentReading:
    here = f"{where}: lectura"
    data = _object(raw, here)
    _check_keys(data, frozenset({"estado"}), _READING_KEYS, here)
    state_text = _text(data, "estado", here)
    state = next((s for s in READING_STATES if s == state_text), None)
    if state is None:
        raise _Invalid(
            f"{here}: estado: valor no reconocido (válidos: {', '.join(READING_STATES)})"
        )
    read_by = _text(data, "leido_por", here) if "leido_por" in data else None
    read_on = _date(_text(data, "leido_en", here), here, "leido_en") if "leido_en" in data else None
    quote = _text(data, "cita_breve", here) if "cita_breve" in data else None
    try:
        return DocumentReading(
            state=state,
            read_by=read_by,
            read_on=read_on,
            brief_quote=quote,
            mentions=_mentions(data, here),
        )
    except InvalidHistoricalDocumentError as exc:
        raise _Invalid(f"{here}: {exc}") from exc


def _document(raw: object, position: int) -> HistoricalDocument:
    where = f"documento {position}"
    data = _object(raw, where)
    _check_keys(data, _DOC_KEYS, _DOC_KEYS, where)
    text = {key: _text(data, key, where) for key in _DOC_TEXT_KEYS}
    reading = _reading(data["lectura"], where)
    document_date = _date(text["fecha_documento"], where, "fecha_documento")
    consulted = _date(text["consultado"], where, "consultado")
    try:
        return HistoricalDocument(
            id=text["id"],
            identifier=text["identificador"],
            listing_title=text["titulo_listado"],
            document_date=document_date,
            bulletin_number=text["numero_boletin"],
            pages=text["paginas"],
            url=text["url"],
            pdf_sha256=text["pdf_sha256"],
            consulted_on=consulted,
            licence=text["licencia"],
            reading=reading,
        )
    except InvalidHistoricalDocumentError as exc:
        raise _Invalid(f"{where}: {exc}") from exc


def parse_historical_documents(text: str) -> HistoricalDocumentCatalog:
    """Valida el texto completo del fichero; lanza `_Invalid`."""
    try:
        document = json.loads(text, object_pairs_hook=_no_duplicates)
    except _DuplicateKey as exc:
        raise _Invalid("el documento: tiene una clave JSON repetida") from exc
    except json.JSONDecodeError as exc:
        raise _Invalid(f"no es JSON válido (línea {exc.lineno}, columna {exc.colno})") from exc
    top = _object(document, "el documento")
    keys = frozenset({"formato", "documentos"})
    _check_keys(top, keys, keys, "el documento")
    if top["formato"] != FORMAT:
        raise _Invalid(f"el documento: formato: debe ser {FORMAT}")
    raw_documents = top["documentos"]
    if not isinstance(raw_documents, list):
        raise _Invalid("el documento: documentos: debe ser una lista")
    documents = tuple(_document(raw, k) for k, raw in enumerate(raw_documents, 1))
    try:
        return HistoricalDocumentCatalog(documents=documents)
    except InvalidHistoricalDocumentError as exc:
        raise _Invalid(str(exc)) from exc


class CuratedHistoricalDocuments:
    """Lee `<root>/documentos_historicos.json` (por defecto `curated/normativa/`)."""

    def __init__(self, root: Path = Path("curated/normativa")) -> None:
        self._root = root

    def path(self) -> Path:
        return self._root / FILE_NAME

    def catalog(self) -> HistoricalDocumentCatalog | None:
        """`None` si el fichero no existe; lanza `HistoricalDocumentFileError` si no vale."""
        path = self.path()
        if not path.is_file():
            return None
        try:
            raw = path.read_bytes()
        except OSError as exc:
            raise HistoricalDocumentFileError(str(path), "no se puede leer") from exc
        if len(raw) > MAX_BYTES:
            raise HistoricalDocumentFileError(str(path), f"pasa de {MAX_BYTES} bytes")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HistoricalDocumentFileError(str(path), "no es UTF-8") from exc
        try:
            return parse_historical_documents(text)
        except _Invalid as exc:
            raise HistoricalDocumentFileError(str(path), str(exc)) from exc

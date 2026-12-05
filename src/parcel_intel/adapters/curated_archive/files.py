"""Lectura estricta del catálogo de citas de archivo de PARES — historia #623, ADR 0112.

`<root>/<ine>/pares.json` (por defecto `curated/archivo/`) es entrada humana versionada en
un repo **público**, bajo la guardia de `curated/**`. Formato cerrado `catalogo_archivo@1`:

    {"formato": "catalogo_archivo@1", "municipio": "<ine>", "licencia": PARES_LICENCE,
     "fichas": [{"fondo", "archivo", "signatura", "id_ficha" | "localidad", "url",
                 "fecha_documento", "tema", "municipios", "observaciones", "consultado"}]}

Cualquier otra clave (un título, una descripción, una nota...) rechaza el fichero entero,
igual que un tipo JSON distinto, un valor fuera del modelo, una clave JSON duplicada, más
de 200 000 bytes o un fichero que no es UTF-8. Todo o nada. Orden: (1) JSON, tamaño y
claves duplicadas; (2) estructura y lista blanca de claves; (3) `archive_text_problem` sobre
cada cadena salvo el valor de `formato`; (4) construcción de las entidades. Con stdlib
`json`, no pydantic: sus errores repiten el valor (lección de #168). Los mensajes nombran
la posición («ficha 3») y el campo; las claves desconocidas se cuentan sin nombrarlas.
"""

import json
from datetime import date
from pathlib import Path

from parcel_intel.domain.archive_citation import (
    ARCHIVE_CODES,
    ARCHIVE_FUNDS,
    ARCHIVE_OBSERVATIONS,
    ARCHIVE_THEMES,
    PARES_LICENCE,
    ArchiveCatalog,
    ArchiveCitation,
    InvalidArchiveCitationError,
    archive_text_problem,
)
from parcel_intel.domain.municipality import HITO_MUNICIPALITY_CODES
from parcel_intel.ports.errors import ArchiveCatalogFileError

FILE_NAME = "pares.json"
FORMAT = "catalogo_archivo@1"
MAX_BYTES = 200_000

_TOP_KEYS = frozenset({"formato", "municipio", "licencia", "fichas"})
_REQUIRED_KEYS = frozenset(
    {
        "fondo",
        "archivo",
        "signatura",
        "url",
        "fecha_documento",
        "tema",
        "municipios",
        "observaciones",
        "consultado",
    }
)
_LINK_KEYS = frozenset({"id_ficha", "localidad"})
_TEXT_KEYS = ("fondo", "archivo", "signatura", "url", "fecha_documento", "tema", "consultado")
_LIST_KEYS = ("municipios", "observaciones")


class _Invalid(Exception):
    """Motivo de rechazo, ya sin valores; se convierte en `ArchiveCatalogFileError`."""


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


def _choice[T: str](value: str, options: tuple[T, ...], where: str, field: str) -> T:
    match = next((option for option in options if option == value), None)
    if match is None:
        raise _Invalid(f"{where}: {field}: valor no reconocido (válidos: {', '.join(options)})")
    return match


def _date(value: str, where: str, field: str) -> date:
    if len(value) != 10:
        raise _Invalid(f"{where}: {field}: debe ser una fecha AAAA-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise _Invalid(f"{where}: {field}: debe ser una fecha AAAA-MM-DD") from exc


def _check_structure(document: object) -> tuple[dict[str, object], list[dict[str, object]]]:
    """Paso (2): estructura, tipos y lista blanca de claves."""
    top = _object(document, "el documento")
    _check_keys(top, _TOP_KEYS, _TOP_KEYS, "el documento")
    if top["formato"] != FORMAT:
        raise _Invalid(f"el documento: formato: debe ser {FORMAT}")
    for key in ("municipio", "licencia"):
        if not isinstance(top[key], str):
            raise _Invalid(f"el documento: {key}: debe ser texto")
    raw_records = top["fichas"]
    if not isinstance(raw_records, list):
        raise _Invalid("el documento: fichas: debe ser una lista")
    records: list[dict[str, object]] = []
    for position, raw in enumerate(raw_records, 1):
        where = f"ficha {position}"
        data = _object(raw, where)
        _check_keys(data, _REQUIRED_KEYS, _REQUIRED_KEYS | _LINK_KEYS, where)
        if len(_LINK_KEYS & set(data)) != 1:
            raise _Invalid(f"{where}: debe llevar exactamente una de id_ficha o localidad")
        for key in (*_TEXT_KEYS, *(_LINK_KEYS & set(data))):
            if not isinstance(data[key], str):
                raise _Invalid(f"{where}: {key}: debe ser texto")
        for key in _LIST_KEYS:
            items = data[key]
            if not isinstance(items, list) or not all(isinstance(i, str) for i in items):
                raise _Invalid(f"{where}: {key}: debe ser una lista de textos")
        records.append(data)
    return top, records


def _check_texts(top: dict[str, object], records: list[dict[str, object]]) -> None:
    """Paso (3): la barrera sobre cada cadena, salvo el valor de `formato`."""
    for key in ("municipio", "licencia"):
        problem = archive_text_problem(str(top[key]))
        if problem is not None:
            raise _Invalid(f"el documento: {key}: {problem}")
    for position, data in enumerate(records, 1):
        for key in sorted(data):
            value = data[key]
            texts = [str(i) for i in value] if isinstance(value, list) else [str(value)]
            for text in texts:
                problem = archive_text_problem(text)
                if problem is not None:
                    raise _Invalid(f"ficha {position}: {key}: {problem}")


def _strings(value: object) -> list[str]:
    return [str(item) for item in value] if isinstance(value, list) else []


def _citation(data: dict[str, object], position: int, licence: str) -> ArchiveCitation:
    where = f"ficha {position}"
    text = {key: str(data[key]) for key in (*_TEXT_KEYS, *(_LINK_KEYS & set(data)))}
    lists = {key: _strings(data[key]) for key in _LIST_KEYS}
    fund = _choice(text["fondo"], ARCHIVE_FUNDS, where, "fondo")
    archive = _choice(text["archivo"], ARCHIVE_CODES, where, "archivo")
    theme = _choice(text["tema"], ARCHIVE_THEMES, where, "tema")
    observations = tuple(
        _choice(item, ARCHIVE_OBSERVATIONS, where, "observaciones")
        for item in lists["observaciones"]
    )
    consulted = _date(text["consultado"], where, "consultado")
    try:
        return ArchiveCitation(
            fund=fund,
            archive=archive,
            signature=text["signatura"],
            record_id=text.get("id_ficha"),
            locality=text.get("localidad"),
            url=text["url"],
            document_date=text["fecha_documento"],
            theme=theme,
            municipalities=tuple(lists["municipios"]),
            observations=observations,
            consulted_on=consulted,
            licence=licence,
        )
    except InvalidArchiveCitationError as exc:
        raise _Invalid(f"{where}: {exc}") from exc


def parse_catalog(text: str, municipality_code: str) -> ArchiveCatalog:
    """Valida el texto completo de un `pares.json` de `municipality_code`; lanza `_Invalid`."""
    try:
        document = json.loads(text, object_pairs_hook=_no_duplicates)
    except _DuplicateKey as exc:
        raise _Invalid("el documento: tiene una clave JSON repetida") from exc
    except json.JSONDecodeError as exc:
        raise _Invalid(f"no es JSON válido (línea {exc.lineno}, columna {exc.colno})") from exc
    top, records = _check_structure(document)
    _check_texts(top, records)
    if top["municipio"] != municipality_code:
        raise _Invalid("el documento: municipio: no coincide con su carpeta")
    if top["licencia"] != PARES_LICENCE:
        raise _Invalid("el documento: licencia: no es la de PARES")
    licence = PARES_LICENCE
    citations = [_citation(data, k, licence) for k, data in enumerate(records, 1)]
    try:
        return ArchiveCatalog(municipality_code=municipality_code, citations=tuple(citations))
    except InvalidArchiveCitationError as exc:
        raise _Invalid(str(exc)) from exc


class CuratedArchiveCatalog:
    """Implementa `ArchiveCatalogSource` sobre `<root>/<ine>/pares.json`."""

    def __init__(self, root: Path = Path("curated/archivo")) -> None:
        self._root = root

    def path(self, municipality_code: str) -> Path:
        return self._root / municipality_code / FILE_NAME

    def catalog(self, municipality_code: str) -> ArchiveCatalog | None:
        if municipality_code not in HITO_MUNICIPALITY_CODES:
            raise ArchiveCatalogFileError(str(self._root), "fuera del ámbito")
        path = self.path(municipality_code)
        if not path.is_file():
            return None
        try:
            raw = path.read_bytes()
        except OSError as exc:
            raise ArchiveCatalogFileError(str(path), "no se puede leer") from exc
        if len(raw) > MAX_BYTES:
            raise ArchiveCatalogFileError(str(path), f"pasa de {MAX_BYTES} bytes")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ArchiveCatalogFileError(str(path), "no es UTF-8") from exc
        try:
            return parse_catalog(text, municipality_code)
        except _Invalid as exc:
            raise ArchiveCatalogFileError(str(path), str(exc)) from exc

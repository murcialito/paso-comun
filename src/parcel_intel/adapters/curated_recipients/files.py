"""Lectura estricta del catálogo de destinatarios de los informes — historia #568, ADR 0105.

`<root>/destinatarios.json` (por defecto `curated/informes/`) es entrada humana versionada
en un repo **público**, bajo la guardia de `curated/**`. Formato cerrado `destinatarios@1`:

    {"formato": "destinatarios@1",
     "destinatarios": [{"id", "tipo", "nombre", "organo"?, "unidad"?, "competencias",
                        "municipios", "procedencia": {"url", "consultado", "licencia"}}]}

Cualquier otra clave (un correo, un teléfono, una dirección, una nota...) rechaza el
fichero entero, igual que un tipo JSON distinto, un valor fuera del modelo, un id
repetido, una clave JSON duplicada, más de 200 000 bytes o un fichero que no es UTF-8.
Todo o nada. Con stdlib `json`, no pydantic: sus errores repiten el valor de entrada
(lección de #168). Los mensajes nombran solo la posición («destinatario 3») y el campo;
las claves desconocidas se cuentan sin nombrarlas.
"""

import json
from datetime import date
from pathlib import Path
from typing import TypeVar

from parcel_intel.domain.report_recipient import (
    COMPETENCE_AREAS,
    RECIPIENT_KINDS,
    CompetenceArea,
    InvalidRecipientError,
    Recipient,
    RecipientCatalog,
    RecipientKind,
    RecipientProvenance,
)
from parcel_intel.ports.errors import RecipientCatalogFileError

FILE_NAME = "destinatarios.json"
FORMAT = "destinatarios@1"
MAX_BYTES = 200_000

_TOP_KEYS = frozenset({"formato", "destinatarios"})
_REQUIRED_KEYS = frozenset({"id", "tipo", "nombre", "competencias", "municipios", "procedencia"})
_OPTIONAL_KEYS = frozenset({"organo", "unidad"})
_PROVENANCE_KEYS = frozenset({"url", "consultado", "licencia"})

_T = TypeVar("_T", bound=str)


class _Invalid(Exception):
    """Motivo de rechazo, ya sin valores; se convierte en `RecipientCatalogFileError`."""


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
        if unknown:
            parts.append(f"{unknown} claves desconocidas")
        raise _Invalid(f"{where}: {'; '.join(parts)}")


def _text(data: dict[str, object], key: str, where: str) -> str:
    value = data[key]
    if not isinstance(value, str):
        raise _Invalid(f"{where}: {key}: debe ser texto")
    return value


def _optional_text(data: dict[str, object], key: str, where: str) -> str | None:
    if key not in data:
        return None
    return _text(data, key, where)


def _choice(value: object, options: tuple[_T, ...], where: str, field: str) -> _T:
    match = next((option for option in options if option == value), None)
    if match is None:
        raise _Invalid(f"{where}: {field}: valor no reconocido (válidos: {', '.join(options)})")
    return match


def _list(data: dict[str, object], key: str, where: str) -> list[object]:
    value = data[key]
    if not isinstance(value, list):
        raise _Invalid(f"{where}: {key}: debe ser una lista")
    return value


def _date(data: dict[str, object], key: str, where: str) -> date:
    value = data[key]
    if not isinstance(value, str) or len(value) != 10:
        raise _Invalid(f"{where}: {key}: debe ser una fecha AAAA-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise _Invalid(f"{where}: {key}: debe ser una fecha AAAA-MM-DD") from exc


def _provenance(raw: object, where: str) -> RecipientProvenance:
    data = _object(raw, f"{where}: procedencia")
    _check_keys(data, _PROVENANCE_KEYS, _PROVENANCE_KEYS, f"{where}: procedencia")
    url = _text(data, "url", f"{where}: procedencia")
    consulted = _date(data, "consultado", f"{where}: procedencia")
    licence = _text(data, "licencia", f"{where}: procedencia")
    return RecipientProvenance(url=url, consulted_on=consulted, licence=licence)


def _parse_recipient(raw: object, position: int) -> Recipient:
    where = f"destinatario {position}"
    data = _object(raw, where)
    _check_keys(data, _REQUIRED_KEYS, _REQUIRED_KEYS | _OPTIONAL_KEYS, where)
    try:
        recipient_id = _text(data, "id", where)
        kind: RecipientKind = _choice(data["tipo"], RECIPIENT_KINDS, where, "tipo")
        name = _text(data, "nombre", where)
        parent_body = _optional_text(data, "organo", where)
        unit = _optional_text(data, "unidad", where)
        competences: tuple[CompetenceArea, ...] = tuple(
            _choice(item, COMPETENCE_AREAS, where, "competencias")
            for item in _list(data, "competencias", where)
        )
        municipalities: list[str] = []
        for item in _list(data, "municipios", where):
            if not isinstance(item, str):
                raise _Invalid(f"{where}: municipios: cada código INE es texto")
            municipalities.append(item)
        provenance = _provenance(data["procedencia"], where)
        return Recipient(
            recipient_id=recipient_id,
            kind=kind,
            name=name,
            unit=unit,
            parent_body=parent_body,
            competences=competences,
            municipalities=tuple(municipalities),
            provenance=provenance,
        )
    except InvalidRecipientError as exc:
        raise _Invalid(f"{where}: {exc}") from exc


def parse_catalog(text: str) -> RecipientCatalog:
    """Valida el texto completo de un `destinatarios.json`; lanza `_Invalid` con el motivo."""
    try:
        document = json.loads(text, object_pairs_hook=_no_duplicates)
    except _DuplicateKey as exc:
        raise _Invalid("el documento: tiene una clave JSON repetida") from exc
    except json.JSONDecodeError as exc:
        raise _Invalid(f"no es JSON válido (línea {exc.lineno}, columna {exc.colno})") from exc
    top = _object(document, "el documento")
    _check_keys(top, _TOP_KEYS, _TOP_KEYS, "el documento")
    if top["formato"] != FORMAT:
        raise _Invalid(f"el documento: formato: debe ser {FORMAT}")
    raw_recipients = top["destinatarios"]
    if not isinstance(raw_recipients, list):
        raise _Invalid("el documento: destinatarios: debe ser una lista")
    recipients = [_parse_recipient(raw, position) for position, raw in enumerate(raw_recipients, 1)]
    seen: dict[str, int] = {}
    for position, recipient in enumerate(recipients, 1):
        if recipient.recipient_id in seen:
            raise _Invalid(f"destinatario {position}: id: repetido (destinatario {seen[recipient.recipient_id]})")
        seen[recipient.recipient_id] = position
    try:
        return RecipientCatalog(recipients=tuple(recipients))
    except InvalidRecipientError as exc:  # pragma: no cover - ya comprobado arriba
        raise _Invalid(str(exc)) from exc


class CuratedRecipientCatalog:
    """Implementa `RecipientCatalogSource` sobre `<root>/destinatarios.json`."""

    def __init__(self, root: Path = Path("curated/informes")) -> None:
        self._root = root

    @property
    def path(self) -> Path:
        return self._root / FILE_NAME

    def catalog(self) -> RecipientCatalog:
        path = self.path
        if not path.is_file():
            raise RecipientCatalogFileError(
                str(path), "no existe (un catálogo vacío es un fichero válido sin destinatarios)"
            )
        try:
            raw = path.read_bytes()
        except OSError as exc:
            raise RecipientCatalogFileError(str(path), "no se puede leer") from exc
        if len(raw) > MAX_BYTES:
            raise RecipientCatalogFileError(str(path), f"pasa de {MAX_BYTES} bytes")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise RecipientCatalogFileError(str(path), "no es UTF-8") from exc
        try:
            return parse_catalog(text)
        except _Invalid as exc:
            raise RecipientCatalogFileError(str(path), str(exc)) from exc

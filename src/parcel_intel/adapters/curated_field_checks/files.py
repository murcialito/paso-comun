"""Lectura estricta de las comprobaciones de campo — historia #655, ADR 0123 (§3).

`<root>/<ine>/<alias>.json` (por defecto `curated/campo/`) es entrada humana versionada en un
repo **público**, escrita por `importar-campo` (#658) en una PR del fundador. Formato `campo@1`,
un fichero por revisora:

    {"formato": "campo@1", "municipio": "28043",
     "comprobaciones": [{"coleccion": "indicios", "id": "<tramo_id>", "indicio": "<id público>",
                         "resultado": "comprobado_en_campo", "mes": "2026-12",
                         "huella_sha256": "<64 hex>", "registrado_por": "<alias = fichero>",
                         "registrado_en": "2026-12-03T10:00:00+00:00", "registro_id": "<16 hex>"}]}

`indicio` solo (y siempre) en `indicios`. Lista cerrada de claves: `nota`, `notas`, `fotos` o
`comprobado_en` son claves desconocidas (se cuentan, no se nombran). La barrera de
`archive_text_problem` (referencia catastral, localizador, DNI/NIE/NIF, correo, sociedad)
se pasa a toda cadena salvo el valor de `formato`, **antes** de la forma de cada campo
(lección de #623). Una sola entrada por (colección, id). Sin directorio del municipio: sin
comprobaciones (transición). De `curated/candidatos/` y `curated/indicios/` solo lee
`<ine>/traslados/` (historia #847, ADR 0148): los traslados entran en el set.

Con stdlib `json`, no pydantic: sus errores repiten el valor de entrada, y aquí ningún mensaje
puede repetirlo. Los mensajes solo nombran campos, posiciones («comprobación 3») e ids ya
validados.
"""

import json
import re
from datetime import datetime
from pathlib import Path

from parcel_intel.adapters.curated_candidates.files import (
    InvalidReviewFile,
    check_keys,
    object_of,
)
from parcel_intel.adapters.curated_candidates.transfers import read_no_transfers, read_transfers
from parcel_intel.domain.archive_citation import archive_text_problem
from parcel_intel.domain.field_check import (
    FIELD_COLLECTIONS,
    FIELD_RESULTS,
    FieldCheck,
    FieldCheckSet,
    FieldCollection,
    FieldResult,
    InvalidFieldCheckError,
    is_field_id,
)
from parcel_intel.domain.human_review import github_user_key, is_github_user
from parcel_intel.domain.review_transfer import NoTransfer, ReviewTransfer
from parcel_intel.ports.errors import FieldCheckFileError, ReviewTransferFileError

FIELD_CHECK_FORMAT = "campo@1"
MAX_FILE_BYTES = 2_000_000

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_TOP_KEYS = frozenset({"formato", "municipio", "comprobaciones"})
_REQUIRED_KEYS = frozenset(
    {
        "coleccion",
        "id",
        "resultado",
        "mes",
        "huella_sha256",
        "registrado_por",
        "registrado_en",
        "registro_id",
    }
)
_ALLOWED_KEYS = _REQUIRED_KEYS | {"indicio"}
_KNOWN_FIELDS = _TOP_KEYS | _ALLOWED_KEYS


class _DuplicateKey(Exception):
    pass


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
    found: dict[str, object] = {}
    for key, value in pairs:
        if key in found:
            raise _DuplicateKey
        found[key] = value
    return found


def _load(text: str) -> object:
    try:
        return json.loads(text, object_pairs_hook=_no_duplicates)
    except _DuplicateKey as exc:
        raise InvalidReviewFile("el documento: una clave repetida") from exc
    except json.JSONDecodeError as exc:
        raise InvalidReviewFile(
            f"no es JSON válido (línea {exc.lineno}, columna {exc.colno})"
        ) from exc
    except RecursionError as exc:
        raise InvalidReviewFile("el documento: anidado demasiado hondo") from exc


def _text_barrier(text: str, where: str, field: str) -> None:
    problem = archive_text_problem(text)
    if problem is not None:
        raise InvalidReviewFile(f"{where}: {field} {problem}" if field else f"{where}: {problem}")


def _scan(value: object, where: str, field: str) -> None:
    if isinstance(value, str):
        _text_barrier(value, where, field)
    elif isinstance(value, dict):
        for key, child in value.items():
            _text_barrier(key, where, "una clave")
            _scan(child, where, key if key in _KNOWN_FIELDS else "un campo")
    elif isinstance(value, list):
        for child in value:
            _scan(child, where, field)


def _barrier(top: object) -> None:
    """Pasa a toda cadena, salvo el valor de `formato`, la barrera de formas. Va antes que la
    forma de cada campo."""
    if not isinstance(top, dict):
        return
    for key, value in top.items():
        _text_barrier(key, "el documento", "una clave")
        if key == "formato":
            continue
        if key == "comprobaciones" and isinstance(value, list):
            for position, raw in enumerate(value, start=1):
                _scan(raw, f"comprobación {position}", "")
        else:
            _scan(value, "el documento", key if key in _KNOWN_FIELDS else "un campo")


def _text(data: dict[str, object], key: str, where: str) -> str:
    value = data.get(key)
    if not isinstance(value, str):
        raise InvalidReviewFile(f"{where}: {key} debe ser texto")
    return value


def _parse_check(raw: object, position: int, alias: str) -> FieldCheck:
    where = f"comprobación {position}"
    data = object_of(raw, where)
    collection = data.get("coleccion")
    if not isinstance(collection, str) or collection not in FIELD_COLLECTIONS:
        check_keys(data, _REQUIRED_KEYS, _ALLOWED_KEYS, where)
        raise InvalidReviewFile(
            f"{where}: coleccion no reconocida (válidas: {', '.join(FIELD_COLLECTIONS)})"
        )
    element_id = data.get("id")
    if not is_field_id(collection, element_id):
        check_keys(data, _REQUIRED_KEYS, _ALLOWED_KEYS, where)
        raise InvalidReviewFile(f"{where}: id no cumple el formato de su colección")
    assert isinstance(element_id, str)  # garantizado por is_field_id
    check_keys(data, _REQUIRED_KEYS, _ALLOWED_KEYS, element_id)
    result = _text(data, "resultado", element_id)
    if result not in FIELD_RESULTS:
        raise InvalidReviewFile(
            f"{element_id}: resultado no reconocido (válidos: {', '.join(FIELD_RESULTS)})"
        )
    checked_by = _text(data, "registrado_por", element_id)
    if checked_by != alias:
        raise InvalidReviewFile(
            f"{element_id}: registrado_por no coincide con el nombre del fichero"
        )
    registered_raw = _text(data, "registrado_en", element_id)
    try:
        registered_at = datetime.fromisoformat(registered_raw)
    except ValueError as exc:
        raise InvalidReviewFile(f"{element_id}: registrado_en no es un instante ISO 8601") from exc
    indicio = data.get("indicio")
    if indicio is not None and not isinstance(indicio, str):
        raise InvalidReviewFile(f"{element_id}: indicio debe ser texto")
    try:
        return FieldCheck(
            collection=_as_collection(collection),
            element_id=element_id,
            result=_as_result(result),
            month=_text(data, "mes", element_id),
            fingerprint=_text(data, "huella_sha256", element_id),
            checked_by=checked_by,
            registered_at=registered_at,
            record_id=_text(data, "registro_id", element_id),
            indicio=indicio,
        )
    except InvalidFieldCheckError as exc:
        raise InvalidReviewFile(str(exc)) from exc


def _as_collection(value: str) -> FieldCollection:
    return "indicios" if value == "indicios" else "candidatos"


def _as_result(value: str) -> FieldResult:
    return "comprobado_en_campo" if value == "comprobado_en_campo" else "no_comprobable"


def parse_field_checks(text: str, municipality_code: str, alias: str) -> tuple[FieldCheck, ...]:
    """Valida el texto completo de un `<alias>.json`; lanza `InvalidReviewFile` con el motivo
    (sin valores)."""
    document = _load(text)
    _barrier(document)
    top = object_of(document, "el documento")
    check_keys(top, _TOP_KEYS, _TOP_KEYS, "el documento")
    if top["formato"] != FIELD_CHECK_FORMAT:
        raise InvalidReviewFile(f"el documento: formato debe ser {FIELD_CHECK_FORMAT}")
    if top["municipio"] != municipality_code:
        raise InvalidReviewFile("municipio no coincide con el directorio")
    entries = top["comprobaciones"]
    if not isinstance(entries, list):
        raise InvalidReviewFile("comprobaciones debe ser una lista")
    checks = tuple(
        _parse_check(raw, position, alias) for position, raw in enumerate(entries, start=1)
    )
    seen: set[tuple[str, str]] = set()
    for check in checks:
        if check.key in seen:
            raise InvalidReviewFile(f"{check.element_id}: comprobación repetida en el fichero")
        seen.add(check.key)
    return checks


def _read(path: Path, shown: str) -> str:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise FieldCheckFileError(str(path), f"{shown}: no se puede leer") from exc
    if len(data) > MAX_FILE_BYTES:
        raise FieldCheckFileError(str(path), f"{shown}: pasa de {MAX_FILE_BYTES} bytes")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise FieldCheckFileError(str(path), f"{shown}: no es UTF-8") from exc


class CuratedFieldCheckFiles:
    """Implementa `FieldCheckSource` sobre `<root>/<ine>/<alias>.json`."""

    def __init__(self, root: Path, transfers_root: Path | None = None) -> None:
        self._root = root
        # Los traslados viven junto a las revisiones: `curated/{indicios,candidatos}/<ine>/`.
        self._transfers_root = transfers_root if transfers_root is not None else root.parent

    def directory(self, municipality_code: str) -> Path:
        return self._root / municipality_code

    def checks(self, municipality_code: str) -> FieldCheckSet:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError("código INE de 5 dígitos esperado")
        directory = self.directory(municipality_code)
        if not directory.is_dir():
            return FieldCheckSet()
        entries = sorted(directory.iterdir(), key=lambda p: p.name)
        for entry in entries:
            # El nombre puede ser el valor rechazado: el mensaje no lo repite.
            if not entry.is_file() or entry.suffix != ".json" or not is_github_user(entry.stem):
                raise FieldCheckFileError(str(directory), "un fichero no se llama <usuario>.json")
        aliases: set[str] = set()
        found: list[FieldCheck] = []
        for entry in entries:
            shown = f"{municipality_code}/{entry.name}"
            alias = github_user_key(entry.stem)
            if alias in aliases:
                raise FieldCheckFileError(str(directory), "dos ficheros de la misma revisora")
            aliases.add(alias)
            try:
                found.extend(parse_field_checks(_read(entry, shown), municipality_code, entry.stem))
            except InvalidReviewFile as exc:
                raise FieldCheckFileError(str(entry), f"{shown}: {exc}") from exc
        transfers, unmatched = self._transfers(municipality_code)
        return FieldCheckSet(tuple(found), transfers, unmatched)

    def _transfers(
        self, municipality_code: str
    ) -> tuple[tuple[ReviewTransfer, ...], tuple[NoTransfer, ...]]:
        """Traslados y `sin_traslado` de las dos colecciones (#847, ADR 0148), indicios
        primero."""
        found: list[ReviewTransfer] = []
        listed: list[NoTransfer] = []
        for collection in ("indicios", "candidatos"):
            directory = self._transfers_root / collection / municipality_code
            try:
                found.extend(read_transfers(directory, collection, municipality_code))
                listed.extend(read_no_transfers(directory, collection, municipality_code))
            except ReviewTransferFileError as exc:
                raise FieldCheckFileError(exc.path, exc.detail) from exc
        return tuple(found), tuple(listed)

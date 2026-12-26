"""Ficheros de traslado de revisiones — historia #847, ADR 0148 (`traslado_revision@1`).

`curated/<indicios|candidatos>/<ine>/traslados/<AAAA-MM-DD>-<criterio_destino>.json`, uno por
pasada y nunca editado:

    {"metodo": "traslado_revision@1", "municipio": "28043", "coleccion": "indicios",
     "fecha": "2026-12-21",
     "criterio_origen": "discrepancia_trazados v3", "criterio_destino": "discrepancia_trazados v4",
     "umbral_solape": 0.5,
     "procedencia": {"commit_site_datos": "<40 hex>" | null,
                     "candidatos_anteriores": "<ruta>" | null},
     "traslados": [{"origen": "<id>", "origen_indicio": "<id>", "huella_origen": "<64 hex>",
                    "destino": "<id>", "destino_indicio": "<id>", "huella_destino": "<64 hex>",
                    "solape": 0.83}],
     "sin_traslado": [{"origen": "<id>", "motivo": "sin_pareja", "relacionados": []}]}

En `candidatos` no van `origen_indicio` ni `destino_indicio`. Lo usan los lectores de revisiones
de indicios y de candidatos y el de comprobaciones de campo, que meten los traslados en su set
(los ports no cambian). Con stdlib `json`, no pydantic: los mensajes son fijos y nunca repiten
valores (lección de #565); las claves desconocidas se rechazan sin nombrarlas.
"""

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import cast

from parcel_intel.domain.review_transfer import (
    BAD_FINGERPRINT,
    TRANSFER_METHOD,
    InvalidReviewTransferError,
    NoTransfer,
    NoTransferReason,
    ReviewTransfer,
    ReviewTransferFile,
    TransferCollection,
)
from parcel_intel.ports.errors import ReviewTransferFileError

TRANSFERS_DIRECTORY = "traslados"


class InvalidReviewFile(Exception):
    """Motivo fijo (sin valores) por el que un fichero de traslado no vale."""


FILE_NAME_RE = re.compile(r"^(20[0-9]{2}-[01][0-9]-[0-3][0-9])-[a-z0-9_-]{1,80}\.json$")
_DATE_RE = re.compile(r"^20[0-9]{2}-[01][0-9]-[0-3][0-9]$")
_COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")
_PATH_RE = re.compile(r"^[A-Za-z0-9_./-]{1,200}$")
_MUNICIPALITY_RE = re.compile(r"^[0-9]{5}$")
_TOP_KEYS = frozenset(
    {
        "metodo",
        "municipio",
        "coleccion",
        "fecha",
        "criterio_origen",
        "criterio_destino",
        "umbral_solape",
        "procedencia",
        "traslados",
        "sin_traslado",
    }
)
_PROVENANCE_KEYS = frozenset({"commit_site_datos", "candidatos_anteriores"})
_TRANSFER_KEYS = {
    "indicios": frozenset(
        {
            "origen",
            "origen_indicio",
            "huella_origen",
            "destino",
            "destino_indicio",
            "huella_destino",
            "solape",
        }
    ),
    "candidatos": frozenset({"origen", "huella_origen", "destino", "huella_destino", "solape"}),
}
_NO_TRANSFER_KEYS = frozenset({"origen", "motivo", "relacionados"})


def file_name(document: ReviewTransferFile) -> str:
    """`<AAAA-MM-DD>-<criterio_destino>.json`, con el criterio en minúsculas y lo que no es
    `[a-z0-9_]` cambiado por `-`."""
    slug = re.sub(r"[^a-z0-9_]+", "-", document.target_criterion.lower()).strip("-")
    return f"{document.date}-{slug[:80] or 'criterio'}.json"


def _keys(data: Mapping[str, object], expected: frozenset[str], where: str) -> None:
    if set(data) != expected:
        raise InvalidReviewFile(f"{where}: claves que no son las del formato")


def _object(value: object, where: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise InvalidReviewFile(f"{where}: debe ser un objeto")
    return cast(dict[str, object], value)


def _text(value: object, where: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 200:
        raise InvalidReviewFile(f"{where}: debe ser un texto no vacío")
    return value


def _optional(value: object, pattern: re.Pattern[str], where: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        raise InvalidReviewFile(f"{where}: no tiene la forma esperada")
    return value


def _transfer(raw: object, collection: TransferCollection, position: int) -> ReviewTransfer:
    where = f"traslado {position}"
    data = _object(raw, where)
    _keys(data, _TRANSFER_KEYS[collection], where)
    for key in ("huella_origen", "huella_destino"):
        if not isinstance(data[key], str):
            raise InvalidReviewFile(BAD_FINGERPRINT)
    return ReviewTransfer(
        collection=collection,
        origin_id=cast(str, data["origen"]),
        origin_indicio=cast(str | None, data.get("origen_indicio")),
        origin_fingerprint=cast(str, data["huella_origen"]),
        target_id=cast(str, data["destino"]),
        target_indicio=cast(str | None, data.get("destino_indicio")),
        target_fingerprint=cast(str, data["huella_destino"]),
        overlap=cast(float, data["solape"]),
    )


def _no_transfer(raw: object, collection: TransferCollection, position: int) -> NoTransfer:
    where = f"sin_traslado {position}"
    data = _object(raw, where)
    _keys(data, _NO_TRANSFER_KEYS, where)
    related = data["relacionados"]
    if not isinstance(related, list):
        raise InvalidReviewFile(f"{where}: relacionados debe ser una lista")
    return NoTransfer(
        collection=collection,
        origin_id=cast(str, data["origen"]),
        reason=cast(NoTransferReason, data["motivo"]),
        related=tuple(cast(list[str], related)),
    )


def parse_transfer_file(
    text: str, collection: TransferCollection, municipality_code: str, name: str
) -> ReviewTransferFile:
    """Valida un fichero de traslado entero; `InvalidReviewFile` con un motivo fijo."""
    try:
        raw = json.loads(text)
    except ValueError as exc:
        raise InvalidReviewFile("el documento no es un JSON legible") from exc
    top = _object(raw, "el documento")
    _keys(top, _TOP_KEYS, "el documento")
    if top["metodo"] != TRANSFER_METHOD:
        raise InvalidReviewFile("metodo no es traslado_revision@1")
    if top["municipio"] != municipality_code:
        raise InvalidReviewFile("municipio no coincide con el directorio")
    if top["coleccion"] != collection:
        raise InvalidReviewFile("coleccion no coincide con el directorio")
    date = top["fecha"]
    match = FILE_NAME_RE.fullmatch(name)
    if not isinstance(date, str) or _DATE_RE.fullmatch(date) is None:
        raise InvalidReviewFile("fecha debe tener la forma AAAA-MM-DD")
    if match is None or match.group(1) != date:
        raise InvalidReviewFile("el nombre del fichero no empieza por su fecha")
    threshold = top["umbral_solape"]
    if isinstance(threshold, bool) or not isinstance(threshold, int | float):
        raise InvalidReviewFile("umbral_solape debe ser un número")
    provenance = _object(top["procedencia"], "procedencia")
    _keys(provenance, _PROVENANCE_KEYS, "procedencia")
    transfers, no_transfers = top["traslados"], top["sin_traslado"]
    if not isinstance(transfers, list) or not isinstance(no_transfers, list):
        raise InvalidReviewFile("traslados y sin_traslado deben ser listas")
    try:
        return ReviewTransferFile(
            collection=collection,
            municipality_code=municipality_code,
            date=date,
            origin_criterion=_text(top["criterio_origen"], "criterio_origen"),
            target_criterion=_text(top["criterio_destino"], "criterio_destino"),
            threshold=float(threshold),
            commit=_optional(provenance["commit_site_datos"], _COMMIT_RE, "procedencia"),
            previous_candidates=_optional(
                provenance["candidatos_anteriores"], _PATH_RE, "procedencia"
            ),
            transfers=tuple(
                _transfer(item, collection, position)
                for position, item in enumerate(transfers, start=1)
            ),
            no_transfers=tuple(
                _no_transfer(item, collection, position)
                for position, item in enumerate(no_transfers, start=1)
            ),
        )
    except InvalidReviewTransferError as exc:
        raise InvalidReviewFile(str(exc)) from exc


def transfer_document(document: ReviewTransferFile) -> dict[str, object]:
    def transfer(t: ReviewTransfer) -> dict[str, object]:
        entry: dict[str, object] = {"origen": t.origin_id}
        if document.collection == "indicios":
            entry["origen_indicio"] = t.origin_indicio
        entry["huella_origen"] = t.origin_fingerprint
        entry["destino"] = t.target_id
        if document.collection == "indicios":
            entry["destino_indicio"] = t.target_indicio
        entry["huella_destino"] = t.target_fingerprint
        entry["solape"] = t.overlap
        return entry

    return {
        "metodo": TRANSFER_METHOD,
        "municipio": document.municipality_code,
        "coleccion": document.collection,
        "fecha": document.date,
        "criterio_origen": document.origin_criterion,
        "criterio_destino": document.target_criterion,
        "umbral_solape": document.threshold,
        "procedencia": {
            "commit_site_datos": document.commit,
            "candidatos_anteriores": document.previous_candidates,
        },
        "traslados": [transfer(t) for t in document.transfers],
        "sin_traslado": [
            {"origen": n.origin_id, "motivo": n.reason, "relacionados": list(n.related)}
            for n in document.no_transfers
        ],
    }


def read_transfers(
    directory: Path, collection: TransferCollection, municipality_code: str
) -> tuple[ReviewTransfer, ...]:
    """Los traslados de `<directory>/traslados/`, en orden de nombre (de fecha). Sin directorio,
    ninguno. `ReviewTransferFileError` con la ruta y un motivo fijo si algo no vale."""
    return tuple(
        t
        for parsed in _read_files(directory, collection, municipality_code)
        for t in parsed.transfers
    )


def read_no_transfers(
    directory: Path, collection: TransferCollection, municipality_code: str
) -> tuple[NoTransfer, ...]:
    """Los `sin_traslado` de esos mismos ficheros (ADR 0148 §4, enmienda de 2026-12-23)."""
    return tuple(
        n
        for parsed in _read_files(directory, collection, municipality_code)
        for n in parsed.no_transfers
    )


def _read_files(
    directory: Path, collection: TransferCollection, municipality_code: str
) -> list[ReviewTransferFile]:
    folder = directory / TRANSFERS_DIRECTORY
    if not folder.is_dir():
        return []
    entries = sorted(folder.iterdir(), key=lambda p: p.name)
    found: list[ReviewTransferFile] = []
    for entry in entries:
        if not entry.is_file() or FILE_NAME_RE.fullmatch(entry.name) is None:
            # El nombre puede ser el valor rechazado: el mensaje no lo repite.
            raise ReviewTransferFileError(
                str(folder),
                f"{TRANSFERS_DIRECTORY}/: un fichero no se llama <fecha>-<criterio>.json",
            )
        shown = f"{TRANSFERS_DIRECTORY}/{entry.name}"
        try:
            text = entry.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise ReviewTransferFileError(str(entry), f"{shown}: no se puede leer") from exc
        try:
            parsed = parse_transfer_file(text, collection, municipality_code, entry.name)
        except InvalidReviewFile as exc:
            raise ReviewTransferFileError(str(entry), f"{shown}: {exc}") from exc
        found.append(parsed)
    return found


class CuratedReviewTransferFiles:
    """Implementa `ReviewTransferSink` sobre `<curated>/<colección>/<ine>/traslados/`."""

    def __init__(self, curated_root: Path) -> None:
        self._root = curated_root

    def path(self, document: ReviewTransferFile) -> Path:
        return (
            self._root
            / document.collection
            / document.municipality_code
            / TRANSFERS_DIRECTORY
            / file_name(document)
        )

    def exists(self, document: ReviewTransferFile) -> bool:
        return self.path(document).exists()

    def write(self, document: ReviewTransferFile) -> str:
        if _MUNICIPALITY_RE.fullmatch(document.municipality_code) is None:
            raise ValueError("código INE de 5 dígitos esperado")
        path = self.path(document)
        text = json.dumps(transfer_document(document), ensure_ascii=False, indent=2) + "\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("x", encoding="utf-8") as handle:
                handle.write(text)
        except FileExistsError as exc:
            raise ReviewTransferFileError(
                str(path), "el fichero de traslado ya existe y nunca se edita"
            ) from exc
        return (
            f"{document.collection}/{document.municipality_code}/{TRANSFERS_DIRECTORY}/{path.name}"
        )

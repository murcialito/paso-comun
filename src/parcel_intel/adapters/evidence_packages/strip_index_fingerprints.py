"""Huellas de franjas desde el `indice.json` de los paquetes de franjas (historia #775, ADR 0127).
Lee solo `<dir>/<ine>/indice.json` (`indice_paquetes_franjas@1`). Los errores nombran rutas de
claves, nunca el valor leído."""

import json
import re
from collections.abc import Mapping
from pathlib import Path

from parcel_intel.domain.candidate_review import is_sha256
from parcel_intel.domain.strip_package import (
    STRIP_INDEX_FILE_NAME,
    STRIP_INDEX_SCHEMA,
    strip_package_problems,
)
from parcel_intel.domain.strip_review_import import is_strip_item_id
from parcel_intel.ports.errors import StripFingerprintFileError

MAX_INDEX_BYTES = 2_000_000
_MUNICIPALITY_RE = re.compile(r"\d{5}")


class _DuplicateKey(Exception):
    pass


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKey
        result[key] = value
    return result


def _read_document(path: Path, where: str) -> dict[str, object]:
    try:
        size = path.stat().st_size
        if size > MAX_INDEX_BYTES:
            raise StripFingerprintFileError(where, f"pasa de {MAX_INDEX_BYTES} bytes")
        document = json.loads(path.read_bytes().decode("utf-8"), object_pairs_hook=_no_duplicates)
    except _DuplicateKey as error:
        raise StripFingerprintFileError(where, "una clave JSON está repetida") from error
    except OSError as error:
        raise StripFingerprintFileError(where, "no se puede leer") from error
    except (UnicodeDecodeError, ValueError) as error:
        raise StripFingerprintFileError(where, "no es JSON UTF-8 válido") from error
    if not isinstance(document, dict):
        raise StripFingerprintFileError(where, "el documento debe ser un objeto JSON")
    return document


class StripIndexFingerprints:
    """Implementa `StripFingerprintSource` sobre `<packages_dir>/<ine>/indice.json`."""

    def __init__(self, packages_dir: Path) -> None:
        self._dir = packages_dir

    def fingerprints(self, municipality_code: str) -> Mapping[str, str] | None:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError("código INE de 5 dígitos esperado")
        path = self._dir / municipality_code / STRIP_INDEX_FILE_NAME
        where = f"{municipality_code}/{STRIP_INDEX_FILE_NAME}"
        if not path.is_file():
            return None
        document = _read_document(path, where)
        if strip_package_problems(document, "indice"):
            raise StripFingerprintFileError(where, f"no cumple el esquema {STRIP_INDEX_SCHEMA}")
        if document.get("municipio") != municipality_code:
            raise StripFingerprintFileError(where, "municipio: no es el pedido")
        entries = document.get("franjas")
        if not isinstance(entries, list):
            raise StripFingerprintFileError(where, "franjas: debe ser una lista")
        found: dict[str, str] = {}
        for entry in entries:
            strip_id = entry.get("franja_id") if isinstance(entry, dict) else None
            sha256 = entry.get("franja_sha256") if isinstance(entry, dict) else None
            if not is_strip_item_id(strip_id):
                raise StripFingerprintFileError(where, "franjas.franja_id: no válido")
            if not is_sha256(sha256):
                raise StripFingerprintFileError(
                    where, "franjas.franja_sha256: no es un sha256 en minúsculas"
                )
            assert isinstance(strip_id, str) and isinstance(sha256, str)
            if strip_id in found:
                raise StripFingerprintFileError(where, "franjas.franja_id: repetido")
            found[strip_id] = sha256
        return found

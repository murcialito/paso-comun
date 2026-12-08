"""Huellas de candidatos desde el `indice.json` de los paquetes de evidencia (historia #708,
ADR 0127). Lee solo `<dir>/<ine>/indice.json` (`indice_paquetes@1`); no abre los paquetes por
candidato, porque `datos-privados sincronizar` ya comprobó el sha256 del tar. Los errores
nombran rutas de claves, nunca el valor leído."""

import json
import re
from pathlib import Path

from parcel_intel.domain.candidate_review import (
    CandidateFingerprints,
    InvalidCandidateReviewError,
    is_candidate_id,
    is_sha256,
)
from parcel_intel.domain.evidence_package import INDEX_FILE_NAME, package_document_problems
from parcel_intel.ports.errors import CandidateFingerprintFileError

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


class EvidenceIndexFingerprints:
    """Implementa `CandidateFingerprintSource` sobre `<packages_dir>/<ine>/indice.json`."""

    def __init__(self, packages_dir: Path) -> None:
        self._dir = packages_dir

    def fingerprints(self, municipality_code: str) -> CandidateFingerprints | None:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError("código INE de 5 dígitos esperado")
        path = self._dir / municipality_code / INDEX_FILE_NAME
        where = f"{municipality_code}/{INDEX_FILE_NAME}"
        if not path.is_file():
            return None
        document = _read_document(path, where)
        if package_document_problems(document, "indice"):
            raise CandidateFingerprintFileError(where, "no cumple el esquema indice_paquetes@1")
        if document.get("municipio") != municipality_code:
            raise CandidateFingerprintFileError(where, "municipio: no es el pedido")
        entries = document.get("candidatos")
        if not isinstance(entries, list):
            raise CandidateFingerprintFileError(where, "candidatos: debe ser una lista")
        pairs: list[tuple[str, str]] = []
        for entry in entries:
            candidate_id = entry.get("candidate_id") if isinstance(entry, dict) else None
            sha256 = entry.get("candidate_sha256") if isinstance(entry, dict) else None
            if not is_candidate_id(candidate_id):
                raise CandidateFingerprintFileError(where, "candidatos.candidate_id: no válido")
            if not is_sha256(sha256):
                raise CandidateFingerprintFileError(
                    where, "candidatos.candidate_sha256: no es un sha256 en minúsculas"
                )
            assert isinstance(candidate_id, str) and isinstance(sha256, str)
            pairs.append((candidate_id, sha256))
        if len({candidate_id for candidate_id, _ in pairs}) != len(pairs):
            raise CandidateFingerprintFileError(where, "candidatos.candidate_id: repetido")
        try:
            return CandidateFingerprints(municipality_code, tuple(sorted(pairs)))
        except InvalidCandidateReviewError as error:
            raise CandidateFingerprintFileError(where, "candidatos: no válidos") from error


def _read_document(path: Path, where: str) -> dict[str, object]:
    try:
        size = path.stat().st_size
    except OSError as error:
        raise CandidateFingerprintFileError(where, "no se puede leer") from error
    if size > MAX_INDEX_BYTES:
        raise CandidateFingerprintFileError(where, f"pasa de {MAX_INDEX_BYTES} bytes")
    try:
        text = path.read_bytes().decode("utf-8")
        document = json.loads(text, object_pairs_hook=_no_duplicates)
    except _DuplicateKey as error:
        raise CandidateFingerprintFileError(where, "una clave JSON está repetida") from error
    except (OSError, UnicodeDecodeError, ValueError) as error:
        raise CandidateFingerprintFileError(where, "no es JSON UTF-8 válido") from error
    if not isinstance(document, dict):
        raise CandidateFingerprintFileError(where, "el documento debe ser un objeto JSON")
    return document

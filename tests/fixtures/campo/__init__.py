"""Ayudantes SINTÉTICOS para las comprobaciones de campo (historia #655, ADR 0123).

Reutilizan la fixture publicada de #563 (`tests/fixtures/backoffice_indicios`: `ID_A`…`ID_D`) y los
candidatos de #168 (`tests/fixtures/candidatos_revision`). Nada es real: ids, alias, huellas y
fechas están inventados, y no hay notas, fotos ni nombres de foto. Los ficheros se escriben en
`tmp_path`; nunca se crea `curated/campo/`.
"""

import json
from pathlib import Path

from parcel_intel.domain.candidate_review import candidate_fingerprint
from tests.fixtures.candidatos_revision import generar as candidatos
from tests.fixtures.indicios_revision import (
    ID_A,
    ID_B,
    ID_C,
    ID_D,
    INDICIO_AB,
    INDICIO_D,
    INE,
    fingerprint_of,
)

__all__ = [
    "ID_A",
    "ID_B",
    "ID_C",
    "ID_D",
    "INDICIO_AB",
    "INDICIO_D",
    "INE",
    "RECORD_1",
    "candidate_entry",
    "candidate_ids",
    "check_entry",
    "document_text",
    "fingerprint_of",
    "write_checks",
]

RECORD_1 = "0123456789abcdef"
REGISTERED_AT = "2026-12-03T10:00:00+00:00"


def candidate_ids() -> dict[str, str]:
    return {name: c.candidate_id for name, c in candidatos.candidates().items()}


def _fingerprint_or_fixed(tramo: str) -> str:
    """Huella actual del tramo de la fixture; para un id que no existe, una fija."""
    try:
        return fingerprint_of(tramo)
    except ValueError:
        return "d" * 64


def check_entry(
    tramo: str,
    indicio: str,
    alias: str,
    result: str = "comprobado_en_campo",
    month: str = "2026-12",
    sha: str | None = None,
    record_id: str = RECORD_1,
    at: str = REGISTERED_AT,
) -> dict[str, object]:
    return {
        "coleccion": "indicios",
        "id": tramo,
        "indicio": indicio,
        "resultado": result,
        "mes": month,
        "huella_sha256": sha if sha is not None else _fingerprint_or_fixed(tramo),
        "registrado_por": alias,
        "registrado_en": at,
        "registro_id": record_id,
    }


def candidate_entry(
    role: str,
    alias: str,
    result: str = "comprobado_en_campo",
    month: str = "2026-12",
    sha: str | None = None,
    record_id: str = RECORD_1,
    at: str = REGISTERED_AT,
) -> dict[str, object]:
    candidate = candidatos.candidates()[role]
    return {
        "coleccion": "candidatos",
        "id": candidate.candidate_id,
        "resultado": result,
        "mes": month,
        "huella_sha256": sha if sha is not None else candidate_fingerprint(candidate),
        "registrado_por": alias,
        "registrado_en": at,
        "registro_id": record_id,
    }


def document_text(entries: list[dict[str, object]], municipio: str = INE) -> str:
    return json.dumps(
        {"formato": "campo@1", "municipio": municipio, "comprobaciones": entries},
        ensure_ascii=False,
    )


def write_checks(
    root: Path, alias: str, entries: list[dict[str, object]], municipio: str = INE
) -> Path:
    directory = root / municipio
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{alias}.json"
    path.write_text(document_text(entries, municipio), encoding="utf-8")
    return path

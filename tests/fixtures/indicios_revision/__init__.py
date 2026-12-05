"""Ayudantes SINTÉTICOS para la revisión de indicios publicados (historia #565).

Reutilizan la fixture publicada de #563 (`tests/fixtures/backoffice_indicios`): cuatro features
(`ID_A`, `ID_B`, `ID_C`, `ID_D`). Nada es real: ids, alias y fechas están inventados.
"""

import json
from pathlib import Path

from parcel_intel.domain.indicio_package import (
    PublishedIndicioFeature,
    PublishedIndicioFile,
    ReviewableIndicio,
    indicio_fingerprint,
    reviewable_indicios,
)
from tests.fixtures.backoffice_indicios.generar import (
    ID_A,
    ID_B,
    ID_C,
    ID_D,
    INDICIO_AB,
    INDICIO_D,
    INE,
    discrepancias_document,
)

__all__ = [
    "ID_A",
    "ID_B",
    "ID_C",
    "ID_D",
    "INDICIO_AB",
    "INDICIO_D",
    "INE",
    "fingerprint_of",
    "published_file",
    "review_entry",
    "reviewables",
    "write_reviews",
]

REVIEWED_AT = "2026-12-03T10:00:00+01:00"


def published_file(document: dict[str, object] | None = None) -> PublishedIndicioFile:
    document = document if document is not None else discrepancias_document()
    raw = document["features"]
    assert isinstance(raw, list)
    features = tuple(
        PublishedIndicioFeature(
            identifier=f["id"], geometry=f["geometry"], properties=f["properties"]
        )
        for f in raw
    )
    return PublishedIndicioFile(
        municipality_code=INE,
        municipality_name="Colmenar de Oreja",
        format="indicios_por_tramo@1",
        notice="aviso",
        attribution=(),
        provenance={},
        features=features,
    )


def reviewables(document: dict[str, object] | None = None) -> tuple[ReviewableIndicio, ...]:
    return reviewable_indicios(published_file(document))


def fingerprint_of(tramo_id: str) -> str:
    (item,) = (i for i in reviewables() if i.tramo_id == tramo_id)
    return indicio_fingerprint(item)


def review_entry(
    tramo: str,
    indicio: str,
    reviewer: str,
    review: str = "aprobado",
    at: str = REVIEWED_AT,
    sha: str | None = "auto",
    note: str | None = None,
) -> dict[str, object]:
    entry: dict[str, object] = {
        "tramo": tramo,
        "indicio": indicio,
        "review": review,
        "reviewed_by": reviewer,
        "reviewed_at": at,
    }
    if sha == "auto":
        sha = fingerprint_of(tramo) if review == "aprobado" else None
    if sha is not None:
        entry["huella_sha256"] = sha
    if note is not None:
        entry["review_note"] = note
    return entry


def write_reviews(
    root: Path, reviewer: str, entries: list[dict[str, object]], municipio: str = INE
) -> Path:
    directory = root / municipio / "revisiones"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{reviewer}.json"
    path.write_text(json.dumps({"municipio": municipio, "revisiones": entries}), encoding="utf-8")
    return path

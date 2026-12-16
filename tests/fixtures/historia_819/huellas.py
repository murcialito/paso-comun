"""Huellas `huella_indicio@1` de los ficheros publicados (historia #819, CA7)."""

import json
from pathlib import Path

from parcel_intel.domain.indicio_package import (
    PublishedIndicioFeature,
    PublishedIndicioFile,
    indicio_fingerprint,
    reviewable_indicios,
)

PILOT = ("28013", "28043", "28052", "28170", "28180")


def published_fingerprints(document: dict[str, object], municipality: str) -> dict[str, object]:
    """Por `tramo_id`: indicio, ids anteriores y huella de un `discrepancias/<INE>.geojson`."""
    raw = document["features"]
    assert isinstance(raw, list)
    file = PublishedIndicioFile(
        municipality_code=municipality,
        municipality_name="",
        format="indicios_por_tramo@1",
        notice="",
        attribution=(),
        provenance={},
        features=tuple(
            PublishedIndicioFeature(
                identifier=f["id"], geometry=f["geometry"], properties=f["properties"]
            )
            for f in raw
        ),
    )
    previous = {f["id"]: f["properties"].get("ids_anteriores", []) for f in raw}
    return {
        i.tramo_id: {
            "indicio": i.indicio,
            "ids_anteriores": previous[i.tramo_id],
            "huella": indicio_fingerprint(i),
        }
        for i in reviewable_indicios(file)
    }


def load(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]

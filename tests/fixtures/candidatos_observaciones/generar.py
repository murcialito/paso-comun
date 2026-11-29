"""Fixtures SINTÉTICAS de las observaciones por vuelo (historia #252, ADR 0063). Nada es real.

Parte de `tests/fixtures/candidatos_publicar/` (candidatos y manifiesto de #172) y calcula
las huellas con `series_fingerprint` sobre ese manifiesto. Regenerar con:

    uv run python -m tests.fixtures.candidatos_observaciones.generar
"""

import json
from pathlib import Path
from typing import Any

from parcel_intel.adapters.comparison_files import JsonComparisonManifestReader
from parcel_intel.domain.disappearance import comparison_series, vintage_label
from parcel_intel.domain.orthophoto import HistoricalVintage
from tests.fixtures.candidatos_publicar import generar as publicar
from tests.fixtures.candidatos_revision import generar as revision

DIRECTORY = Path(__file__).resolve().parent
INE = revision.INE
APPROVED_ID = revision.candidates()["aprobado"].candidate_id  # cb30d538bb5ea601
REVIEWER = revision.REVIEWER
REVIEWED_AT = revision.REVIEWED_AT


def fingerprints(candidate_id: str | None = None) -> dict[HistoricalVintage, str]:
    """Huella actual de cada vuelo de la serie del candidato (por defecto, el aprobado), con el
    manifiesto versionado de `candidatos_publicar`."""
    found = {c.candidate_id: c for c in revision.candidates().values()}
    candidate = found[candidate_id or APPROVED_ID]
    manifest = JsonComparisonManifestReader(publicar.DIRECTORY / "comparacion").get_manifest(INE)
    assert manifest is not None
    comparison = manifest.stretch(candidate.candidate_id)
    assert comparison is not None
    return {e.vintage: e.fingerprint for e in comparison_series(candidate.stretch, comparison)}


def observation(
    vintage: HistoricalVintage, state: str, fingerprint: str, **extra: str
) -> dict[str, str]:
    return {
        "candidate_id": APPROVED_ID,
        "vuelo": vintage_label(vintage),
        "estado": state,
        "reviewed_by": REVIEWER,
        "reviewed_at": REVIEWED_AT,
        "imagen_sha256": fingerprint,
        **extra,
    }


def observations_document() -> dict[str, Any]:
    """CA6: OLISTAT y 2006 visibles; 2017 y 2023 no visibles."""
    huellas = fingerprints()
    states: tuple[tuple[HistoricalVintage, str], ...] = (
        ("OLISTAT", "visible"),
        (2006, "visible"),
        (2017, "no_visible"),
        (2023, "no_visible"),
    )
    return {
        "municipio": INE,
        "observaciones": [observation(v, s, huellas[v]) for v, s in states],
    }


def texts() -> dict[Path, str]:
    text = json.dumps(observations_document(), indent=2, ensure_ascii=False) + "\n"
    return {Path("curated") / INE / "observaciones.json": text}


def main() -> None:
    for relative, text in texts().items():
        path = DIRECTORY / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()

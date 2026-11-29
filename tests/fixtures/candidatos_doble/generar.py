"""Fixtures SINTÉTICAS de la doble revisión de candidatos a corte (historia #237). Nada es real.

Regenera los ficheros de este directorio:

    uv run python -m tests.fixtures.candidatos_doble.generar

Reutiliza el informe sintético de `tests.fixtures.candidatos_revision.generar` (no copia
su GeoJSON: los tests leen `candidatos_revision/candidatos/`). Las revisoras
`revisora-sintetica-a` y `revisora-sintetica-b` son inventadas; el desempate lo firma
`murcialito`, único miembro de `CANDIDATE_TIEBREAKERS` y usuario ya público en `curated/`.

- `curated/revisoras.json`: las dos revisoras activas (doble revisión obligatoria).
- `curated/28043/revisiones/<usuario>.json`: una revisión por revisora y candidato.

Oráculo (`EXPECTED`): doble aprobación, doble rechazo, pendiente de segunda revisión,
disputa con la aprobación caducada, desempate y una huérfana, en el mismo municipio.
Un test comprueba que los ficheros versionados son los que genera este módulo.
"""

import json
from pathlib import Path

from parcel_intel.domain.candidate_review import (
    EffectiveStatus,
    ReviewMode,
    candidate_fingerprint,
)
from tests.fixtures.candidatos_revision import generar as revision

DIRECTORY = Path(__file__).resolve().parent
CURATED = DIRECTORY / "curated"
INE = revision.INE
REVIEWER_A = "revisora-sintetica-a"
REVIEWER_B = "revisora-sintetica-b"
TIEBREAKER = "murcialito"
EFFECTIVE_FROM = "2026-12-01"

AT_10 = "2026-11-28T10:00:00+01:00"
AT_11 = "2026-11-28T11:00:00+01:00"
AT_12 = "2026-11-28T12:00:00+01:00"

REJECT_NOTE = "El camino se ve en la ortofoto reciente; sin corte aparente."
APPROVE_NOTE = "Comparado con la ortofoto: el trazado no se distingue."
TIEBREAK_NOTE = "Desempate: revisadas las dos decisiones y la serie de imágenes."

EXPECTED: dict[str, tuple[EffectiveStatus, ReviewMode | None]] = {
    "aprobado": ("approved", "doble"),
    "rechazado": ("rejected", "doble"),
    "propuesto": ("proposed", None),
    "caducado": ("en_disputa", None),
    "sin_revision": ("approved", "desempate"),
}
"""Estado y modalidad de cada candidato de `candidatos_revision.generar.candidates()`."""


def _approve(
    candidate_id: str, user: str, at: str, sha256: str, note: str | None = None
) -> dict[str, object]:
    entry: dict[str, object] = {
        "candidate_id": candidate_id,
        "review": "aprobado",
        "reviewed_by": user,
        "reviewed_at": at,
        "candidate_sha256": sha256,
    }
    if note is not None:
        entry["review_note"] = note
    return entry


def _reject(candidate_id: str, user: str, at: str) -> dict[str, object]:
    return {
        "candidate_id": candidate_id,
        "review": "rechazado",
        "reviewed_by": user,
        "reviewed_at": at,
        "review_note": REJECT_NOTE,
    }


def reviewer_documents() -> dict[str, dict[str, object]]:
    """Documento de `revisiones/<usuario>.json`, por usuario."""
    found = revision.candidates()

    def cid(role: str) -> str:
        return found[role].candidate_id

    def sha(role: str) -> str:
        return candidate_fingerprint(found[role])

    stale = candidate_fingerprint(revision.stale_variant(found["caducado"]))
    a = [
        _approve(cid("aprobado"), REVIEWER_A, AT_10, sha("aprobado"), APPROVE_NOTE),
        _reject(cid("rechazado"), REVIEWER_A, AT_10),
        _approve(cid("propuesto"), REVIEWER_A, AT_10, sha("propuesto")),
        _approve(cid("caducado"), REVIEWER_A, AT_10, stale),
        _approve(cid("sin_revision"), REVIEWER_A, AT_10, sha("sin_revision")),
        _approve(revision.orphan_id(), REVIEWER_A, AT_10, "0" * 64),
    ]
    b = [
        _approve(cid("aprobado"), REVIEWER_B, AT_11, sha("aprobado")),
        _reject(cid("rechazado"), REVIEWER_B, AT_10),
        _reject(cid("caducado"), REVIEWER_B, AT_10),
        _reject(cid("sin_revision"), REVIEWER_B, AT_10),
    ]
    tiebreak = [
        _approve(cid("sin_revision"), TIEBREAKER, AT_12, sha("sin_revision"), TIEBREAK_NOTE),
    ]
    return {
        REVIEWER_A: {"municipio": INE, "revisiones": a},
        REVIEWER_B: {"municipio": INE, "revisiones": b},
        TIEBREAKER: {"municipio": INE, "revisiones": tiebreak},
    }


def roster_document() -> dict[str, object]:
    return {"revisoras": [REVIEWER_A, REVIEWER_B], "vigente_desde": EFFECTIVE_FROM}


def _json(document: object) -> str:
    return json.dumps(document, ensure_ascii=False, indent=1, sort_keys=False) + "\n"


def texts() -> dict[Path, str]:
    """Texto de cada fichero de la fixture, por ruta relativa a este directorio."""
    found: dict[Path, str] = {Path("curated") / "revisoras.json": _json(roster_document())}
    for user, document in reviewer_documents().items():
        found[Path("curated") / INE / "revisiones" / f"{user}.json"] = _json(document)
    return found


def main() -> None:
    for relative, text in texts().items():
        path = DIRECTORY / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()

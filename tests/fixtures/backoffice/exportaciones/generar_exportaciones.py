"""Exportaciones SINTÉTICAS `exportacion@1` del backoffice (historia #418). Nada es real.

Regenera los ficheros de este directorio:

    uv run python -m tests.fixtures.backoffice.exportaciones.generar_exportaciones

Parten del informe sintético de `tests/fixtures/candidatos_revision/` (su fichero interno
`candidatos/28043.geojson`) y calculan las huellas con `candidate_fingerprint`, así nunca se
copian a mano. Las revisoras son las inventadas de `candidatos_doble` (`revisora-sintetica-a`,
`revisora-sintetica-b`) y el desempate lo firma `murcialito`, único desempatador.

- `doble.json` (régimen doble): `aprobado` con dos aprobaciones (`doble`), `rechazado` con dos
  rechazos (`doble`) y `sin_revision` con aprobación, rechazo y desempate que aprueba
  (`desempate`); una disputa sin desempate cuenta en `no_exportados`.
- `transicion.json` (régimen de transición): `aprobado` aprobado y `rechazado` rechazado por
  una sola revisora (`simple`).

Un test compara lo versionado con lo que genera este módulo (lección de #295).
"""

import json
from pathlib import Path
from typing import Any

from parcel_intel.domain.backoffice_export import NOT_EXPORTED_REASONS
from parcel_intel.domain.candidate_review import candidate_fingerprint
from tests.fixtures.candidatos_doble import generar as doble
from tests.fixtures.candidatos_revision import generar as revision

DIRECTORY = Path(__file__).resolve().parent
INE = revision.INE
REVIEWER_A = doble.REVIEWER_A
REVIEWER_B = doble.REVIEWER_B
TIEBREAKER = doble.TIEBREAKER
EXPORTED_AT = "2026-12-01T12:00:00Z"
AT_9 = "2026-12-01T09:00:00Z"
AT_910 = "2026-12-01T09:10:00Z"
AT_10 = "2026-12-01T10:00:00Z"

EXPECTED: dict[str, dict[str, tuple[str, str]]] = {
    "doble": {
        "aprobado": ("approved", "doble"),
        "rechazado": ("rejected", "doble"),
        "sin_revision": ("approved", "desempate"),
    },
    "transicion": {
        "aprobado": ("approved", "simple"),
        "rechazado": ("rejected", "simple"),
    },
}
"""Estado y modalidad que da `reconcile` tras importar cada exportación en un `curated/`
vacío (con `revisoras.json` de las dos revisoras en el régimen doble)."""


def decision(
    role: str, reviewer: str, value: str, at: str, decision_id: str, mode: str
) -> dict[str, Any]:
    candidate = revision.candidates()[role]
    return {
        "candidate_id": candidate.candidate_id,
        "candidate_sha256": candidate_fingerprint(candidate),
        "decision": value,
        "revisora": reviewer,
        "decidido_en": at,
        "decision_id": decision_id,
        "modalidad": mode,
    }


def export(regime: str, decisions: list[dict[str, Any]], **not_exported: int) -> dict[str, Any]:
    exported = {d["candidate_id"] for d in decisions}
    reasons = {reason: not_exported.get(reason, 0) for reason in NOT_EXPORTED_REASONS}
    return {
        "esquema": "exportacion@1",
        "municipio": INE,
        "exportado_en": EXPORTED_AT,
        "regimen": regime,
        "decisiones": sorted(decisions, key=lambda d: (d["candidate_id"], d["decidido_en"])),
        "resumen": {
            "candidatos_con_decisiones": len(exported) + sum(reasons.values()),
            "candidatos_exportados": len(exported),
            "decisiones_exportadas": len(decisions),
            "no_exportados": reasons,
        },
    }


def documents() -> dict[str, dict[str, Any]]:
    a, b, t = REVIEWER_A, REVIEWER_B, TIEBREAKER
    return {
        "doble": export(
            "doble",
            [
                decision("aprobado", a, "aprobado", AT_9, "a000000000000001", "doble"),
                decision("aprobado", b, "aprobado", AT_910, "b000000000000001", "doble"),
                decision("rechazado", a, "rechazado", AT_9, "a000000000000002", "doble"),
                decision("rechazado", b, "rechazado", AT_910, "b000000000000002", "doble"),
                decision("sin_revision", a, "aprobado", AT_9, "a000000000000003", "desempate"),
                decision("sin_revision", b, "rechazado", AT_910, "b000000000000003", "desempate"),
                decision("sin_revision", t, "aprobado", AT_10, "c000000000000003", "desempate"),
            ],
            disputa_sin_desempate=1,
        ),
        "transicion": export(
            "transicion",
            [
                decision("aprobado", a, "aprobado", AT_9, "a000000000000011", "simple"),
                decision("rechazado", a, "rechazado", AT_910, "a000000000000012", "simple"),
            ],
        ),
    }


def text(document: object) -> str:
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


def texts() -> dict[str, str]:
    """Texto de cada fichero de la fixture, por nombre."""
    return {f"{name}.json": text(document) for name, document in documents().items()}


def main() -> None:
    for name, content in texts().items():
        (DIRECTORY / name).write_text(content, encoding="utf-8")


if __name__ == "__main__":
    main()

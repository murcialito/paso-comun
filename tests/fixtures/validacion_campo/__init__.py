"""Ayudantes SINTÉTICOS de los casos de campo (historia #547, ADR 0125).

Arman en `tmp_path` el árbol que lee `casos-campo`: lo publicado de #563
(`tests/fixtures/backoffice_indicios`: `ID_A`…`ID_D`, todos con línea), las revisiones de indicios
(#565), las de candidatos (#168/#237) y las comprobaciones de campo (#655). Los candidatos son los
de `tests/fixtures/candidatos_revision` (solo lectura). Nada es real: ids, alias, huellas y fechas
están inventados, sin notas reales, fotos ni nombres. Nunca se crea `curated/campo/` ni
`curated/validacion/campo/` del repo: todas las rutas van a `tmp_path` (lección de #540).

Los alias de campo se distinguen sin mirar mayúsculas (lección de #655): `campo-uno`,
`campo-dos`, `campo-tres`.
"""

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

from parcel_intel.cli import main as cli
from parcel_intel.domain.candidate_review import candidate_fingerprint
from tests.fixtures.backoffice_indicios.generar import write_published
from tests.fixtures.campo import (
    ID_A,
    ID_B,
    ID_C,
    ID_D,
    INDICIO_AB,
    INDICIO_D,
    INE,
    candidate_entry,
    check_entry,
    fingerprint_of,
    write_checks,
)
from tests.fixtures.candidatos_revision import generar as candidatos
from tests.fixtures.indicios_revision import review_entry, write_reviews

__all__ = [
    "ALIASES",
    "FIELD_1",
    "FIELD_2",
    "FIELD_3",
    "ID_A",
    "ID_B",
    "ID_C",
    "ID_D",
    "INDICIO_AB",
    "INDICIO_D",
    "INE",
    "REVIEWER_A",
    "REVIEWER_B",
    "TIEBREAKER",
    "Tree",
    "approve_candidate",
    "candidate_entry",
    "candidate_id",
    "check_entry",
    "fingerprint_of",
    "reject_candidate",
    "review_entry",
    "tree",
    "write_candidate_reviews",
    "write_checks",
    "write_reviews",
    "write_roster",
]

ROOT = Path(__file__).resolve().parents[3]
CANDIDATES_DIR = ROOT / "tests" / "fixtures" / "candidatos_revision" / "candidatos"

REVIEWER_A = "revisora-sintetica-a"
REVIEWER_B = "revisora-sintetica-b"
TIEBREAKER = "murcialito"  # único desempatador (`REVIEW_TIEBREAKERS`), ya público en `curated/`
FIELD_1 = "campo-uno"
FIELD_2 = "campo-dos"
FIELD_3 = "campo-tres"
ALIASES = (REVIEWER_A, REVIEWER_B, TIEBREAKER, FIELD_1, FIELD_2, FIELD_3)

AT_10 = "2026-12-01T10:00:00+01:00"
AT_11 = "2026-12-01T11:00:00+01:00"
AT_12 = "2026-12-01T12:00:00+01:00"
REJECT_NOTE = "Se ve el camino en la ortofoto reciente."
TIEBREAK_NOTE = "Desempate tras ver las dos decisiones."


@dataclass(frozen=True)
class Tree:
    root: Path

    @property
    def published(self) -> Path:
        return self.root / "pub"

    @property
    def field(self) -> Path:
        return self.root / "curated" / "campo"

    @property
    def indicio_reviews(self) -> Path:
        return self.root / "curated" / "indicios"

    @property
    def candidate_reviews(self) -> Path:
        return self.root / "curated" / "candidatos"

    @property
    def roster(self) -> Path:
        return self.candidate_reviews / "revisoras.json"

    @property
    def output(self) -> Path:
        return self.root / "curated" / "validacion" / "campo"

    @property
    def output_file(self) -> Path:
        return self.output / f"{INE}.json"

    def argv(self, *extra: str, candidates: Path | None = None) -> list[str]:
        return [
            "casos-campo",
            "--municipio",
            INE,
            "--salida",
            str(self.output),
            "--campo",
            str(self.field),
            "--revisiones-indicios",
            str(self.indicio_reviews),
            "--revisiones-candidatos",
            str(self.candidate_reviews),
            "--revisoras",
            str(self.roster),
            "--publicado",
            str(self.published),
            "--entrada-candidatos",
            str(candidates if candidates is not None else CANDIDATES_DIR),
            *extra,
        ]

    def run(self, *extra: str, candidates: Path | None = None) -> int:
        args: argparse.Namespace = cli._build_parser().parse_args(
            self.argv(*extra, candidates=candidates)
        )
        return int(args.func(args))


def tree(tmp_path: Path, document: dict[str, object] | None = None) -> Tree:
    """Árbol vacío con lo publicado escrito (opcionalmente, otro documento de discrepancias)."""
    found = Tree(tmp_path)
    write_published(found.published, discrepancias=document)
    return found


def candidate_id(role: str) -> str:
    return candidatos.candidates()[role].candidate_id


def approve_candidate(role: str, user: str, at: str = AT_10) -> dict[str, object]:
    candidate = candidatos.candidates()[role]
    return {
        "candidate_id": candidate.candidate_id,
        "review": "aprobado",
        "reviewed_by": user,
        "reviewed_at": at,
        "candidate_sha256": candidate_fingerprint(candidate),
    }


def reject_candidate(role: str, user: str, at: str = AT_10) -> dict[str, object]:
    return {
        "candidate_id": candidate_id(role),
        "review": "rechazado",
        "reviewed_by": user,
        "reviewed_at": at,
        "review_note": REJECT_NOTE,
    }


def write_candidate_reviews(root: Path, user: str, entries: list[dict[str, object]]) -> Path:
    directory = root / INE / "revisiones"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{user}.json"
    path.write_text(json.dumps({"municipio": INE, "revisiones": entries}), encoding="utf-8")
    return path


def write_roster(path: Path) -> Path:
    """Dos revisoras activas: doble revisión obligatoria."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"revisoras": [REVIEWER_A, REVIEWER_B], "vigente_desde": "2026-12-01"}),
        encoding="utf-8",
    )
    return path

"""Escritura de `curated/candidatos/<ine>/revisiones/<revisora>.json` — historia #418,
ADR 0094 (desarrolla el §5 del ADR 0078).

Formato de #237 (el que lee `files.py`, que no cambia), serializado de forma determinista:
entradas por `candidate_id`, claves en el orden `candidate_id, review, reviewed_by,
reviewed_at, candidate_sha256, review_note, calificativos` (se omiten las vacías; la última,
de #839 y ADR 0156, solo en un rechazo con calificativos), `indent=2`,
`ensure_ascii=False` y salto de línea final.

Escritura todo o nada por municipio: se prepara el directorio `revisiones/` entero en la
zona hermana `<root>/<ine>/.revisiones-importando/` (copiando byte a byte los ficheros que
no se reescriben) y se sustituye con dos `os.replace`, con vuelta atrás si falla el segundo.
Las zonas temporales se borran siempre. Nunca escribe fuera de `<root>/<ine>/`.
"""

import json
import os
import re
import shutil
from collections.abc import Sequence
from pathlib import Path

from parcel_intel.domain.backoffice_export import ReviewerFile
from parcel_intel.domain.candidate_review import CandidateReview
from parcel_intel.ports.errors import CandidateReviewSinkError

REVIEWERS_DIRECTORY = "revisiones"
STAGING_DIRECTORY = ".revisiones-importando"
PREVIOUS_DIRECTORY = ".revisiones-anterior"

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_REVIEW_LABELS = {"approved": "aprobado", "rejected": "rechazado", "proposed": "propuesto"}


def review_entry(review: CandidateReview) -> dict[str, object]:
    entry: dict[str, object] = {
        "candidate_id": review.candidate_id,
        "review": _REVIEW_LABELS[review.status],
    }
    if review.reviewed_by is not None:
        entry["reviewed_by"] = review.reviewed_by
    if review.reviewed_at is not None:
        entry["reviewed_at"] = review.reviewed_at.isoformat()
    if review.candidate_sha256 is not None:
        entry["candidate_sha256"] = review.candidate_sha256
    if review.review_note is not None:
        entry["review_note"] = review.review_note
    if review.qualifiers:
        entry["calificativos"] = list(review.qualifiers)
    return entry


def serialize_reviewer_file(municipality_code: str, file: ReviewerFile) -> str:
    """Texto de `revisiones/<file.reviewer>.json` (mismo estilo que `revision.json`)."""
    document = {
        "municipio": municipality_code,
        "revisiones": [review_entry(r) for r in sorted(file.reviews, key=lambda r: r.candidate_id)],
    }
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


class CuratedReviewerFilesWriter:
    """Implementa `CandidateReviewSink` sobre `<root>/<ine>/revisiones/`."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def write_reviewer_files(self, municipality_code: str, files: Sequence[ReviewerFile]) -> None:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise CandidateReviewSinkError("código INE de 5 dígitos esperado")
        names = {f"{f.reviewer}.json" for f in files}
        if len(names) != len(files):
            raise CandidateReviewSinkError("dos ficheros para la misma revisora")
        texts = {f"{f.reviewer}.json": serialize_reviewer_file(municipality_code, f) for f in files}
        base = self._root / municipality_code
        target = base / REVIEWERS_DIRECTORY
        staging = base / STAGING_DIRECTORY
        previous = base / PREVIOUS_DIRECTORY
        if previous.exists() and not target.exists():
            # Un corte entre los dos `os.replace` de una ejecución anterior: lo de antes está ahí.
            raise CandidateReviewSinkError(
                f"queda {PREVIOUS_DIRECTORY}/ de una ejecución cortada y no hay revisiones/; "
                "devuélvelo a mano a revisiones/"
            )
        try:
            existing = sorted(target.iterdir(), key=lambda p: p.name) if target.is_dir() else []
        except OSError as error:
            raise CandidateReviewSinkError("no se puede leer revisiones/") from error
        keys = {f.reviewer.lower(): f.reviewer for f in files}
        for entry in existing:
            if not entry.is_file():
                raise CandidateReviewSinkError("revisiones/ contiene algo que no es un fichero")
            reviewer = keys.get(entry.stem.lower())
            if reviewer is not None and entry.stem != reviewer:
                raise CandidateReviewSinkError(
                    "un fichero de revisiones/ coincide sin distinguir mayúsculas con una "
                    "revisora de la exportación"
                )
        try:
            for leftover in (staging, previous):
                if leftover.exists():
                    shutil.rmtree(leftover)
            staging.mkdir(parents=True)
            for entry in existing:
                if entry.name not in texts:
                    (staging / entry.name).write_bytes(entry.read_bytes())
            for name in sorted(texts):
                (staging / name).write_bytes(texts[name].encode("utf-8"))
            if target.exists():
                os.replace(target, previous)
            os.replace(staging, target)
        except OSError as error:
            if previous.exists() and not target.exists():
                os.replace(previous, target)
            raise CandidateReviewSinkError(
                f"no se pudo escribir revisiones/ ({type(error).__name__})"
            ) from error
        finally:
            shutil.rmtree(staging, ignore_errors=True)
            if target.exists():
                shutil.rmtree(previous, ignore_errors=True)

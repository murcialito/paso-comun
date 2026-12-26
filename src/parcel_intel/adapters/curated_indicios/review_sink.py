"""Escritura de `curated/indicios/<ine>/revisiones/<revisora>.json` — historia #566, ADR de
#513 §6 y §9 (patrón del ADR 0094).

Formato de #565 (el que lee `files.py`, que no cambia), serializado de forma determinista:
entradas por `tramo`, claves en el orden `tramo, indicio, review, reviewed_by, reviewed_at,
huella_sha256, review_note` (se omiten las vacías), `indent=2`, `ensure_ascii=False` y salto de
línea final.

Escritura todo o nada por municipio: se prepara el directorio `revisiones/` entero en la zona
hermana `<root>/<ine>/.revisiones-importando/` (copiando byte a byte los ficheros que no se
reescriben) y se sustituye con dos `os.replace`, con vuelta atrás si falla el segundo. Las zonas
temporales se borran siempre. Nunca escribe fuera de `<root>/<ine>/`, y se niega si `<root>` es
un directorio `candidatos` o está dentro de uno.
"""

import json
import os
import re
import shutil
from collections.abc import Sequence
from pathlib import Path

from parcel_intel.domain.indicio_backoffice_export import IndicioReviewerFile
from parcel_intel.domain.indicio_review import IndicioReview
from parcel_intel.ports.errors import IndicioReviewSinkError

REVIEWERS_DIRECTORY = "revisiones"
STAGING_DIRECTORY = ".revisiones-importando"
PREVIOUS_DIRECTORY = ".revisiones-anterior"

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_REVIEW_LABELS = {"approved": "aprobado", "rejected": "rechazado"}


def is_candidates_directory(path: Path) -> bool:
    """`path` es un directorio `candidatos` o está dentro de uno (CA5 de #566)."""
    return "candidatos" in Path(os.path.abspath(path)).parts


def review_entry(review: IndicioReview) -> dict[str, object]:
    entry: dict[str, object] = {
        "tramo": review.tramo_id,
        "indicio": review.indicio,
        "review": _REVIEW_LABELS[review.status],
        "reviewed_by": review.reviewed_by,
        "reviewed_at": review.reviewed_at.isoformat(),
    }
    if review.indicio_sha256 is not None:
        entry["huella_sha256"] = review.indicio_sha256
    if review.review_note is not None:
        entry["review_note"] = review.review_note
    if review.qualifiers:  # #760, ADR 0134 §7: solo si no está vacía
        entry["calificativos"] = list(review.qualifiers)
    if review.rejection_reason is not None:  # #1047: solo en un rechazo y de la lista cerrada
        entry["motivo"] = review.rejection_reason
    return entry


def serialize_reviewer_file(municipality_code: str, file: IndicioReviewerFile) -> str:
    """Texto de `revisiones/<file.reviewer>.json`."""
    document = {
        "municipio": municipality_code,
        "revisiones": [review_entry(r) for r in sorted(file.reviews, key=lambda r: r.tramo_id)],
    }
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


class CuratedIndicioReviewerFilesWriter:
    """Implementa `IndicioReviewSink` sobre `<root>/<ine>/revisiones/`."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def write_reviewer_files(
        self, municipality_code: str, files: Sequence[IndicioReviewerFile]
    ) -> None:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise IndicioReviewSinkError("código INE de 5 dígitos esperado")
        if is_candidates_directory(self._root):
            raise IndicioReviewSinkError("no se escribe nunca bajo curated/candidatos/")
        names = {f"{f.reviewer}.json" for f in files}
        if len(names) != len(files):
            raise IndicioReviewSinkError("dos ficheros para la misma revisora")
        texts = {f"{f.reviewer}.json": serialize_reviewer_file(municipality_code, f) for f in files}
        base = self._root / municipality_code
        target = base / REVIEWERS_DIRECTORY
        staging = base / STAGING_DIRECTORY
        previous = base / PREVIOUS_DIRECTORY
        if previous.exists() and not target.exists():
            # Un corte entre los dos `os.replace` de una ejecución anterior: lo de antes está ahí.
            raise IndicioReviewSinkError(
                f"queda {PREVIOUS_DIRECTORY}/ de una ejecución cortada y no hay revisiones/; "
                "devuélvelo a mano a revisiones/"
            )
        try:
            existing = sorted(target.iterdir(), key=lambda p: p.name) if target.is_dir() else []
        except OSError as error:
            raise IndicioReviewSinkError("no se puede leer revisiones/") from error
        keys = {f.reviewer.lower(): f.reviewer for f in files}
        for entry in existing:
            if not entry.is_file():
                raise IndicioReviewSinkError("revisiones/ contiene algo que no es un fichero")
            reviewer = keys.get(entry.stem.lower())
            if reviewer is not None and entry.stem != reviewer:
                raise IndicioReviewSinkError(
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
            raise IndicioReviewSinkError(
                f"no se pudo escribir revisiones/ ({type(error).__name__})"
            ) from error
        finally:
            shutil.rmtree(staging, ignore_errors=True)
            if target.exists():
                shutil.rmtree(previous, ignore_errors=True)

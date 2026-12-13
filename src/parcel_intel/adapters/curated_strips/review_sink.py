"""Escritura de `curated/franjas/<ine>/revisiones/<revisora>.json` — historia #775, ADR de #769
(patrón de `curated_indicios/review_sink.py`, #566).

Formato cerrado de #534 (el que lee `files.py`, que no cambia), serializado de forma
determinista: entradas por (`senal`, `pieza`), claves en el orden `senal, pieza, review,
reviewed_by, reviewed_at, huella_sha256, review_note` (se omiten las vacías), `indent=2`,
`ensure_ascii=False` y salto de línea final.

Escritura todo o nada por municipio: se prepara el directorio `revisiones/` entero en la zona
hermana `<root>/<ine>/.revisiones-importando/` (copiando byte a byte los ficheros que no se
reescriben) y se sustituye con dos `os.replace`, con vuelta atrás si falla el segundo. Las zonas
temporales se borran siempre. Nunca escribe fuera de `<root>/<ine>/`, y se niega si `<root>` es
un directorio `candidatos`, `indicios` o `campo` o está dentro de uno.
"""

import json
import os
import re
import shutil
from collections.abc import Sequence
from pathlib import Path

from parcel_intel.adapters.curated_strips.files import REVIEWERS_DIRECTORY
from parcel_intel.domain.strip_review import StripReview
from parcel_intel.domain.strip_review_import import StripReviewerFile
from parcel_intel.ports.errors import StripReviewSinkError

STAGING_DIRECTORY = ".revisiones-importando"
PREVIOUS_DIRECTORY = ".revisiones-anterior"
PROTECTED_DIRECTORIES = ("candidatos", "indicios", "campo")

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_REVIEW_LABELS = {"approved": "aprobado", "rejected": "rechazado"}


def is_protected_directory(path: Path) -> bool:
    """`path` es un directorio `candidatos`, `indicios` o `campo`, o está dentro de uno."""
    parts = Path(os.path.abspath(path)).parts
    return any(name in parts for name in PROTECTED_DIRECTORIES)


def review_entry(review: StripReview) -> dict[str, object]:
    entry: dict[str, object] = {
        "senal": review.signal,
        "pieza": review.piece_id,
        "review": _REVIEW_LABELS[review.status],
        "reviewed_by": review.reviewed_by,
        "reviewed_at": review.reviewed_at.isoformat(),
    }
    if review.strip_sha256 is not None:
        entry["huella_sha256"] = review.strip_sha256
    if review.review_note is not None:
        entry["review_note"] = review.review_note
    return entry


def serialize_reviewer_file(municipality_code: str, file: StripReviewerFile) -> str:
    """Texto de `revisiones/<file.reviewer>.json`."""
    document = {
        "municipio": municipality_code,
        "revisiones": [
            review_entry(r) for r in sorted(file.reviews, key=lambda r: (r.signal, r.piece_id))
        ],
    }
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


class CuratedStripReviewerFilesWriter:
    """Implementa `StripReviewSink` sobre `<root>/<ine>/revisiones/`."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def write_reviewer_files(
        self, municipality_code: str, files: Sequence[StripReviewerFile]
    ) -> None:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise StripReviewSinkError("código INE de 5 dígitos esperado")
        if is_protected_directory(self._root):
            raise StripReviewSinkError(
                "no se escribe nunca bajo curated/candidatos/, indicios/ ni campo/"
            )
        names = {f"{f.reviewer}.json" for f in files}
        if len(names) != len(files):
            raise StripReviewSinkError("dos ficheros para la misma revisora")
        texts = {f"{f.reviewer}.json": serialize_reviewer_file(municipality_code, f) for f in files}
        base = self._root / municipality_code
        target = base / REVIEWERS_DIRECTORY
        staging = base / STAGING_DIRECTORY
        previous = base / PREVIOUS_DIRECTORY
        if previous.exists() and not target.exists():
            # Un corte entre los dos `os.replace` de una ejecución anterior: lo de antes está ahí.
            raise StripReviewSinkError(
                f"queda {PREVIOUS_DIRECTORY}/ de una ejecución cortada y no hay revisiones/; "
                "devuélvelo a mano a revisiones/"
            )
        try:
            existing = sorted(target.iterdir(), key=lambda p: p.name) if target.is_dir() else []
        except OSError as error:
            raise StripReviewSinkError("no se puede leer revisiones/") from error
        keys = {f.reviewer.lower(): f.reviewer for f in files}
        for entry in existing:
            if not entry.is_file():
                raise StripReviewSinkError("revisiones/ contiene algo que no es un fichero")
            reviewer = keys.get(entry.stem.lower())
            if reviewer is not None and entry.stem != reviewer:
                raise StripReviewSinkError(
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
            raise StripReviewSinkError(
                f"no se pudo escribir revisiones/ ({type(error).__name__})"
            ) from error
        finally:
            shutil.rmtree(staging, ignore_errors=True)
            if target.exists():
                shutil.rmtree(previous, ignore_errors=True)

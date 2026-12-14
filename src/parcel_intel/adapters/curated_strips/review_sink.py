"""Escritura de `curated/franjas/<ine>/revisiones/<revisora>.json` — historia #775, ADR de #769
(patrón de `curated_indicios/review_sink.py`, #566).

Formato cerrado de #534 (el que lee `files.py`, que no cambia), serializado de forma
determinista: entradas por (`senal`, `pieza`), claves en el orden `senal, pieza, review,
reviewed_by, reviewed_at, huella_sha256, review_note` (se omiten las vacías), `indent=2`,
`ensure_ascii=False` y salto de línea final.

Desde #785 escribe también `retirados/<revisora>.json` (trozos retirados por #416, ADR 0138 §7):
`{municipio, retirados: [{pieza, trozo, review, reviewed_by, reviewed_at, huella_sha256,
review_note}]}`, por (`pieza`, `trozo`). Sin km, líneas, coordenadas ni motivos.

Escritura todo o nada por municipio y sobre los dos directorios a la vez: se prepara cada
directorio entero en una zona hermana `<root>/<ine>/.<nombre>-importando/` (copiando byte a byte
los ficheros que no se reescriben) y se sustituyen con `os.replace`, con vuelta atrás de todos si
falla alguno. Un directorio sin ficheros que escribir no se toca. Las zonas temporales se borran
siempre. Nunca escribe fuera de `<root>/<ine>/`, y se niega si `<root>` es un directorio
`candidatos`, `indicios` o `campo` o está dentro de uno.
"""

import json
import os
import re
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from parcel_intel.adapters.curated_strips.files import REVIEWERS_DIRECTORY
from parcel_intel.domain.strip_review import StripReview
from parcel_intel.domain.strip_review_import import StripReviewerFile, WithdrawnStripReviewerFile
from parcel_intel.domain.withdrawn_strip_review import (
    WITHDRAWN_STRIP_REVIEWS_DIRECTORY,
    WithdrawnStripReview,
)
from parcel_intel.ports.errors import StripReviewSinkError

STAGING_DIRECTORY = ".revisiones-importando"
PREVIOUS_DIRECTORY = ".revisiones-anterior"
WITHDRAWN_STAGING_DIRECTORY = ".retirados-importando"
WITHDRAWN_PREVIOUS_DIRECTORY = ".retirados-anterior"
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


def withdrawn_review_entry(review: WithdrawnStripReview) -> dict[str, object]:
    entry: dict[str, object] = {
        "pieza": review.piece_id,
        "trozo": review.ordinal,
        "review": _REVIEW_LABELS[review.status],
        "reviewed_by": review.reviewed_by,
        "reviewed_at": review.reviewed_at.isoformat(),
        "huella_sha256": review.strip_sha256,
    }
    if review.review_note is not None:
        entry["review_note"] = review.review_note
    return entry


def serialize_withdrawn_reviewer_file(
    municipality_code: str, file: WithdrawnStripReviewerFile
) -> str:
    """Texto de `retirados/<file.reviewer>.json`."""
    document = {
        "municipio": municipality_code,
        "retirados": [
            withdrawn_review_entry(r)
            for r in sorted(file.reviews, key=lambda r: (r.piece_id, r.ordinal))
        ],
    }
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


def serialize_reviewer_file(municipality_code: str, file: StripReviewerFile) -> str:
    """Texto de `revisiones/<file.reviewer>.json`."""
    document = {
        "municipio": municipality_code,
        "revisiones": [
            review_entry(r) for r in sorted(file.reviews, key=lambda r: (r.signal, r.piece_id))
        ],
    }
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


@dataclass(frozen=True)
class _Replacement:
    """Un directorio del municipio que se sustituye entero."""

    name: str
    target: Path
    staging: Path
    previous: Path
    texts: dict[str, str]
    existing: list[Path]


class CuratedStripReviewerFilesWriter:
    """Implementa `StripReviewSink` sobre `<root>/<ine>/revisiones/` y `<root>/<ine>/retirados/`."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def write_reviewer_files(
        self,
        municipality_code: str,
        files: Sequence[StripReviewerFile],
        withdrawn_files: Sequence[WithdrawnStripReviewerFile] = (),
    ) -> None:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise StripReviewSinkError("código INE de 5 dígitos esperado")
        if is_protected_directory(self._root):
            raise StripReviewSinkError(
                "no se escribe nunca bajo curated/candidatos/, indicios/ ni campo/"
            )
        base = self._root / municipality_code
        replacements: list[_Replacement] = []
        if files:
            replacements.append(
                self._prepare(
                    base,
                    REVIEWERS_DIRECTORY,
                    STAGING_DIRECTORY,
                    PREVIOUS_DIRECTORY,
                    {
                        f"{f.reviewer}.json": serialize_reviewer_file(municipality_code, f)
                        for f in files
                    },
                    [f.reviewer for f in files],
                )
            )
        if withdrawn_files:
            replacements.append(
                self._prepare(
                    base,
                    WITHDRAWN_STRIP_REVIEWS_DIRECTORY,
                    WITHDRAWN_STAGING_DIRECTORY,
                    WITHDRAWN_PREVIOUS_DIRECTORY,
                    {
                        f"{f.reviewer}.json": serialize_withdrawn_reviewer_file(
                            municipality_code, f
                        )
                        for f in withdrawn_files
                    },
                    [f.reviewer for f in withdrawn_files],
                )
            )
        self._replace(replacements)

    @staticmethod
    def _prepare(
        base: Path,
        name: str,
        staging_name: str,
        previous_name: str,
        texts: dict[str, str],
        reviewers: list[str],
    ) -> _Replacement:
        if len(texts) != len(reviewers):
            raise StripReviewSinkError("dos ficheros para la misma revisora")
        target = base / name
        previous = base / previous_name
        if previous.exists() and not target.exists():
            # Un corte entre los dos `os.replace` de una ejecución anterior: lo de antes está ahí.
            raise StripReviewSinkError(
                f"queda {previous_name}/ de una ejecución cortada y no hay {name}/; "
                f"devuélvelo a mano a {name}/"
            )
        try:
            existing = sorted(target.iterdir(), key=lambda p: p.name) if target.is_dir() else []
        except OSError as error:
            raise StripReviewSinkError(f"no se puede leer {name}/") from error
        keys = {reviewer.lower(): reviewer for reviewer in reviewers}
        for entry in existing:
            if not entry.is_file():
                raise StripReviewSinkError(f"{name}/ contiene algo que no es un fichero")
            reviewer = keys.get(entry.stem.lower())
            if reviewer is not None and entry.stem != reviewer:
                raise StripReviewSinkError(
                    f"un fichero de {name}/ coincide sin distinguir mayúsculas con una "
                    "revisora de la exportación"
                )
        return _Replacement(name, target, base / staging_name, previous, texts, existing)

    @staticmethod
    def _replace(replacements: list[_Replacement]) -> None:
        """Prepara todas las zonas y las sustituye; si algo falla, devuelve lo que ya se movió."""
        swapped: list[_Replacement] = []
        moved: list[_Replacement] = []  # su destino se movió a `previous` en esta ejecución
        created: list[_Replacement] = []  # directorios que no existían antes
        try:
            for item in replacements:
                for leftover in (item.staging, item.previous):
                    if leftover.exists():
                        shutil.rmtree(leftover)
                item.staging.mkdir(parents=True)
                for entry in item.existing:
                    if entry.name not in item.texts:
                        (item.staging / entry.name).write_bytes(entry.read_bytes())
                for name in sorted(item.texts):
                    (item.staging / name).write_bytes(item.texts[name].encode("utf-8"))
            for item in replacements:
                if item.target.exists():
                    os.replace(item.target, item.previous)
                    moved.append(item)
                else:
                    created.append(item)
                os.replace(item.staging, item.target)
                swapped.append(item)
        except OSError as error:
            for item in created:
                if item in swapped and item.target.exists():
                    shutil.rmtree(item.target)
            for item in moved:  # nunca un `previous` obsoleto de otra ejecución
                if item.previous.exists():
                    if item.target.exists():
                        shutil.rmtree(item.target)
                    os.replace(item.previous, item.target)
            names = "/ y ".join(item.name for item in replacements)
            raise StripReviewSinkError(
                f"no se pudo escribir {names}/ ({type(error).__name__})"
            ) from error
        finally:
            for item in replacements:
                shutil.rmtree(item.staging, ignore_errors=True)
                if item.target.exists():
                    shutil.rmtree(item.previous, ignore_errors=True)

"""Lectura estricta de las revisiones humanas de indicios de franja — historia #534, ADR de #534.

`<root>/<ine>/revisiones/<usuario>.json` (por defecto `curated/franjas/`) es entrada humana
versionada en un repo **público**. Formato cerrado, un fichero por revisora:

    {"municipio": "28043",
     "revisiones": [{"senal": "estrechamiento_via_pecuaria", "pieza": "2804303",
                     "review": "aprobado", "reviewed_by": "<usuario de GitHub>",
                     "reviewed_at": "2026-12-03T10:00:00+01:00",
                     "huella_sha256": "<64 hex>", "review_note": "opcional"}]}

`review` solo `aprobado` o `rechazado`; `reviewed_by` igual al nombre del fichero; una
entrada por (`senal`, `pieza`). El régimen (una o dos revisoras) sale de
`curated/candidatos/revisoras.json`, el mismo fichero de los candidatos. Sin directorio
`revisiones/`: sin revisiones (transición).

Con stdlib `json`, no pydantic: sus errores repiten el valor de entrada, y aquí ningún
mensaje puede repetirlo. Los mensajes solo nombran campos, posiciones («revisión 3») y
`<señal>/<pieza>` ya validados; las claves desconocidas se cuentan sin nombrarlas.
"""

import re
from datetime import datetime
from pathlib import Path

from parcel_intel.adapters.curated_candidates.files import (
    InvalidReviewFile,
    check_keys,
    load_json,
    object_of,
    optional_text,
    parse_roster,
)
from parcel_intel.domain.candidate_review import TRANSITION, ReviewerRoster
from parcel_intel.domain.human_review import github_user_key, is_github_user
from parcel_intel.domain.strip_review import (
    InvalidStripReviewError,
    StripReview,
    StripReviewSet,
    StripReviewStatus,
    is_piece_id,
)
from parcel_intel.domain.strip_signals import STRIP_SIGNALS
from parcel_intel.ports.errors import StripReviewFileError

REVIEWERS_DIRECTORY = "revisiones"

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_TOP_KEYS = frozenset({"municipio", "revisiones"})
_REQUIRED_KEYS = frozenset({"senal", "pieza", "review", "reviewed_by", "reviewed_at"})
_OPTIONAL_KEYS = frozenset({"huella_sha256", "review_note"})
_REVIEW_STATES: dict[str, StripReviewStatus] = {"aprobado": "approved", "rechazado": "rejected"}


def _parse_review(raw: object, position: int, reviewer: str) -> StripReview:
    where = f"revisión {position}"
    data = object_of(raw, where)
    allowed = _REQUIRED_KEYS | _OPTIONAL_KEYS
    signal, piece = data.get("senal"), data.get("pieza")
    if not isinstance(signal, str) or signal not in STRIP_SIGNALS:
        check_keys(data, _REQUIRED_KEYS, allowed, where)
        raise InvalidReviewFile(f"{where}: senal no es una señal de franja reconocida")
    if not is_piece_id(piece):
        check_keys(data, _REQUIRED_KEYS, allowed, where)
        raise InvalidReviewFile(f"{where}: pieza no cumple el formato de id de pieza")
    assert isinstance(piece, str)  # garantizado por is_piece_id
    label = f"{signal}/{piece}"
    check_keys(data, _REQUIRED_KEYS, allowed, label)
    review = data["review"]
    if not isinstance(review, str) or review not in _REVIEW_STATES:
        raise InvalidReviewFile(
            f"{label}: review no reconocido (válidos: {', '.join(_REVIEW_STATES)})"
        )
    reviewed_by = optional_text(data, "reviewed_by", label)
    if reviewed_by != reviewer:
        raise InvalidReviewFile(f"{label}: reviewed_by no coincide con el nombre del fichero")
    reviewed_at_raw = optional_text(data, "reviewed_at", label)
    if reviewed_at_raw is None:
        raise InvalidReviewFile(f"{label}: reviewed_at debe ser texto")
    try:
        reviewed_at = datetime.fromisoformat(reviewed_at_raw)
    except ValueError as exc:
        raise InvalidReviewFile(f"{label}: reviewed_at no es un instante ISO 8601") from exc
    try:
        return StripReview(
            signal=signal,  # type: ignore[arg-type]  # validada contra STRIP_SIGNALS
            piece_id=piece,
            status=_REVIEW_STATES[review],
            reviewed_by=reviewed_by,
            reviewed_at=reviewed_at,
            strip_sha256=optional_text(data, "huella_sha256", label),
            review_note=optional_text(data, "review_note", label),
        )
    except InvalidStripReviewError as exc:
        raise InvalidReviewFile(str(exc)) from exc


def parse_strip_reviews(
    text: str, municipality_code: str, reviewer: str
) -> tuple[StripReview, ...]:
    """Valida el texto completo de un `revisiones/<usuario>.json`; lanza `InvalidReviewFile`
    con el motivo (sin valores)."""
    top = object_of(load_json(text), "el documento")
    check_keys(top, _TOP_KEYS, _TOP_KEYS, "el documento")
    if top["municipio"] != municipality_code:
        raise InvalidReviewFile("municipio no coincide con el directorio")
    revisions = top["revisiones"]
    if not isinstance(revisions, list):
        raise InvalidReviewFile("revisiones debe ser una lista")
    reviews = tuple(
        _parse_review(raw, position, reviewer) for position, raw in enumerate(revisions, start=1)
    )
    seen: set[str] = set()
    for review in reviews:
        if review.key in seen:
            raise InvalidReviewFile(f"{review.key}: senal y pieza repetidas en el fichero")
        seen.add(review.key)
    return reviews


def _read(path: Path, shown: str) -> str:
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise StripReviewFileError(str(path), f"{shown}: no es UTF-8") from exc
    except OSError as exc:
        raise StripReviewFileError(str(path), f"{shown}: no se puede leer") from exc


read_review_file = _read
"""Lectura UTF-8 con errores sin valores; la comparte `withdrawn_files.py` (#783)."""


class CuratedStripReviewFiles:
    """Implementa `StripReviewSource` sobre `<root>/<ine>/revisiones/<usuario>.json` y el
    `revisoras.json` de los candidatos (`roster_path`)."""

    def __init__(self, root: Path, roster_path: Path) -> None:
        self._root = root
        self._roster_path = roster_path

    def reviewers_directory(self, municipality_code: str) -> Path:
        return self._root / municipality_code / REVIEWERS_DIRECTORY

    def reviews(self, municipality_code: str) -> StripReviewSet:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError("código INE de 5 dígitos esperado")
        return StripReviewSet(self._by_reviewer(municipality_code), self._roster())

    def _roster(self) -> ReviewerRoster:
        path = self._roster_path
        if not path.is_file():
            return TRANSITION
        try:
            return parse_roster(_read(path, path.name))
        except InvalidReviewFile as exc:
            raise StripReviewFileError(str(path), f"{path.name}: {exc}") from exc

    def _by_reviewer(self, municipality_code: str) -> tuple[StripReview, ...]:
        directory = self.reviewers_directory(municipality_code)
        if not directory.is_dir():
            return ()
        entries = sorted(directory.iterdir(), key=lambda p: p.name)
        for entry in entries:
            # El nombre puede ser el valor rechazado: el mensaje no lo repite.
            if not entry.is_file() or entry.suffix != ".json" or not is_github_user(entry.stem):
                raise StripReviewFileError(
                    str(directory), f"{REVIEWERS_DIRECTORY}/: un fichero no se llama <usuario>.json"
                )
        files: set[str] = set()
        found: list[StripReview] = []
        for entry in entries:
            shown = f"{REVIEWERS_DIRECTORY}/{entry.name}"
            reviewer = github_user_key(entry.stem)
            if reviewer in files:
                raise StripReviewFileError(
                    str(directory), f"{REVIEWERS_DIRECTORY}/: dos ficheros de la misma revisora"
                )
            files.add(reviewer)
            try:
                found.extend(
                    parse_strip_reviews(_read(entry, shown), municipality_code, entry.stem)
                )
            except InvalidReviewFile as exc:
                raise StripReviewFileError(str(entry), f"{shown}: {exc}") from exc
        return tuple(found)

"""Lectura estricta del registro interno de los trozos retirados por #416 (historia #783, ADR 0138).

`<root>/<ine>/retirados/<usuario>.json` (por defecto `curated/franjas/`) es entrada humana
versionada en un repo **público**. Formato cerrado, un fichero por revisora:

    {"municipio": "28043",
     "retirados": [{"pieza": "2804301", "trozo": 1,
                    "review": "aprobado", "reviewed_by": "<usuario de GitHub>",
                    "reviewed_at": "2026-12-03T10:00:00+01:00",
                    "huella_sha256": "<64 hex>", "review_note": "opcional"}]}

Solo lleva pieza y ordinal: ni km, ni geometría, ni motivo. `review` solo `aprobado` o
`rechazado`; `reviewed_by` igual al nombre del fichero; una entrada por (`pieza`, `trozo`); la
huella es obligatoria en las dos decisiones. El lector de `revisiones/` no mira este directorio y
este no mira aquél. Sin directorio `retirados/`: sin decisiones (transición). Con stdlib `json`,
no pydantic: ningún mensaje repite el valor de entrada.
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
from parcel_intel.adapters.curated_strips.files import read_review_file
from parcel_intel.domain.candidate_review import TRANSITION, ReviewerRoster
from parcel_intel.domain.human_review import github_user_key, is_github_user
from parcel_intel.domain.strip_review import StripReviewStatus, is_piece_id
from parcel_intel.domain.withdrawn_strip_review import (
    WITHDRAWN_STRIP_REVIEWS_DIRECTORY,
    InvalidWithdrawnStripReviewError,
    WithdrawnStripReview,
    WithdrawnStripReviewSet,
)
from parcel_intel.ports.errors import StripReviewFileError

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_TOP_KEYS = frozenset({"municipio", "retirados"})
_REQUIRED_KEYS = frozenset(
    {"pieza", "trozo", "review", "reviewed_by", "reviewed_at", "huella_sha256"}
)
_OPTIONAL_KEYS = frozenset({"review_note"})
_REVIEW_STATES: dict[str, StripReviewStatus] = {"aprobado": "approved", "rechazado": "rejected"}


def _parse_review(raw: object, position: int, reviewer: str) -> WithdrawnStripReview:
    where = f"decisión {position}"
    data = object_of(raw, where)
    allowed = _REQUIRED_KEYS | _OPTIONAL_KEYS
    piece, ordinal = data.get("pieza"), data.get("trozo")
    if not is_piece_id(piece):
        check_keys(data, _REQUIRED_KEYS, allowed, where)
        raise InvalidReviewFile(f"{where}: pieza no cumple el formato de id de pieza")
    assert isinstance(piece, str)  # garantizado por is_piece_id
    if not isinstance(ordinal, int) or isinstance(ordinal, bool):
        check_keys(data, _REQUIRED_KEYS, allowed, where)
        raise InvalidReviewFile(f"{where}: trozo debe ser un entero")
    label = f"retirado/{piece}/{ordinal}"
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
    sha = optional_text(data, "huella_sha256", label)
    if sha is None:
        raise InvalidReviewFile(f"{label}: huella_sha256 debe ser texto")
    try:
        return WithdrawnStripReview(
            piece_id=piece,
            ordinal=ordinal,
            status=_REVIEW_STATES[review],
            reviewed_by=reviewed_by,
            reviewed_at=reviewed_at,
            strip_sha256=sha,
            review_note=optional_text(data, "review_note", label),
        )
    except InvalidWithdrawnStripReviewError as exc:
        raise InvalidReviewFile(str(exc)) from exc


def parse_withdrawn_strip_reviews(
    text: str, municipality_code: str, reviewer: str
) -> tuple[WithdrawnStripReview, ...]:
    """Valida el texto completo de un `retirados/<usuario>.json`; lanza `InvalidReviewFile`
    con el motivo (sin valores)."""
    top = object_of(load_json(text), "el documento")
    check_keys(top, _TOP_KEYS, _TOP_KEYS, "el documento")
    if top["municipio"] != municipality_code:
        raise InvalidReviewFile("municipio no coincide con el directorio")
    decisions = top["retirados"]
    if not isinstance(decisions, list):
        raise InvalidReviewFile("retirados debe ser una lista")
    reviews = tuple(
        _parse_review(raw, position, reviewer) for position, raw in enumerate(decisions, start=1)
    )
    seen: set[str] = set()
    for review in reviews:
        if review.key in seen:
            raise InvalidReviewFile(f"{review.key}: pieza y trozo repetidos en el fichero")
        seen.add(review.key)
    return reviews


class CuratedWithdrawnStripReviewFiles:
    """Implementa `WithdrawnStripReviewSource` sobre `<root>/<ine>/retirados/<usuario>.json` y
    el `revisoras.json` de los candidatos (`roster_path`)."""

    def __init__(self, root: Path, roster_path: Path) -> None:
        self._root = root
        self._roster_path = roster_path

    def reviewers_directory(self, municipality_code: str) -> Path:
        return self._root / municipality_code / WITHDRAWN_STRIP_REVIEWS_DIRECTORY

    def reviews(self, municipality_code: str) -> WithdrawnStripReviewSet:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError("código INE de 5 dígitos esperado")
        return WithdrawnStripReviewSet(self._by_reviewer(municipality_code), self._roster())

    def _roster(self) -> ReviewerRoster:
        path = self._roster_path
        if not path.is_file():
            return TRANSITION
        try:
            return parse_roster(read_review_file(path, path.name))
        except InvalidReviewFile as exc:
            raise StripReviewFileError(str(path), f"{path.name}: {exc}") from exc

    def _by_reviewer(self, municipality_code: str) -> tuple[WithdrawnStripReview, ...]:
        directory = self.reviewers_directory(municipality_code)
        if not directory.is_dir():
            return ()
        name = WITHDRAWN_STRIP_REVIEWS_DIRECTORY
        entries = sorted(directory.iterdir(), key=lambda p: p.name)
        for entry in entries:
            # El nombre puede ser el valor rechazado: el mensaje no lo repite.
            if not entry.is_file() or entry.suffix != ".json" or not is_github_user(entry.stem):
                raise StripReviewFileError(
                    str(directory), f"{name}/: un fichero no se llama <usuario>.json"
                )
        files: set[str] = set()
        found: list[WithdrawnStripReview] = []
        for entry in entries:
            shown = f"{name}/{entry.name}"
            reviewer = github_user_key(entry.stem)
            if reviewer in files:
                raise StripReviewFileError(
                    str(directory), f"{name}/: dos ficheros de la misma revisora"
                )
            files.add(reviewer)
            try:
                found.extend(
                    parse_withdrawn_strip_reviews(
                        read_review_file(entry, shown), municipality_code, entry.stem
                    )
                )
            except InvalidReviewFile as exc:
                raise StripReviewFileError(str(entry), f"{shown}: {exc}") from exc
        return tuple(found)

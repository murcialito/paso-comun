"""Lectura estricta de las revisiones humanas de indicios publicados — historia #565, ADR de #513.

`<root>/<ine>/revisiones/<usuario>.json` (por defecto `curated/indicios/`) es entrada humana
versionada en un repo **público**. Formato cerrado, un fichero por revisora:

    {"municipio": "28043",
     "revisiones": [{"tramo": "<16 hex[-N]>", "indicio": "<16 hex[-N]>",
                     "review": "aprobado", "reviewed_by": "<usuario de GitHub>",
                     "reviewed_at": "2026-12-03T10:00:00+01:00",
                     "huella_sha256": "<64 hex>", "review_note": "opcional"}]}

Los traslados de `<root>/<ine>/traslados/` (historia #847, ADR 0148) entran en el set.

`review` solo `aprobado` o `rechazado`; `reviewed_by` igual al nombre del fichero; una entrada
por `tramo`. El régimen (una o dos revisoras) sale de `curated/candidatos/revisoras.json`, el
mismo fichero de los candidatos. Sin directorio `revisiones/`: sin revisiones (transición).

Con stdlib `json`, no pydantic: sus errores repiten el valor de entrada, y aquí ningún mensaje
puede repetirlo. Los mensajes solo nombran campos, posiciones («revisión 3») y `tramo_id` ya
validados; las claves desconocidas se cuentan sin nombrarlas.
"""

import re
from datetime import datetime
from pathlib import Path
from typing import cast

from parcel_intel.adapters.curated_candidates.files import (
    InvalidReviewFile,
    check_keys,
    load_json,
    object_of,
    optional_text,
    parse_roster,
)
from parcel_intel.adapters.curated_candidates.transfers import read_no_transfers, read_transfers
from parcel_intel.domain.candidate_review import TRANSITION, ReviewerRoster
from parcel_intel.domain.human_review import github_user_key, is_github_user
from parcel_intel.domain.indicio_review import (
    IndicioQualifier,
    IndicioRejectionReason,
    IndicioReview,
    IndicioReviewSet,
    IndicioReviewStatus,
    InvalidIndicioReviewError,
    is_tramo_id,
)
from parcel_intel.ports.errors import IndicioReviewFileError, ReviewTransferFileError

REVIEWERS_DIRECTORY = "revisiones"

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_TOP_KEYS = frozenset({"municipio", "revisiones"})
_REQUIRED_KEYS = frozenset({"tramo", "indicio", "review", "reviewed_by", "reviewed_at"})
_OPTIONAL_KEYS = frozenset(
    {"huella_sha256", "review_note", "calificativos", "motivo"}  # #760, #1047
)
_REVIEW_STATES: dict[str, IndicioReviewStatus] = {"aprobado": "approved", "rechazado": "rejected"}


def _parse_review(raw: object, position: int, reviewer: str) -> IndicioReview:
    where = f"revisión {position}"
    data = object_of(raw, where)
    allowed = _REQUIRED_KEYS | _OPTIONAL_KEYS
    tramo, indicio = data.get("tramo"), data.get("indicio")
    if not is_tramo_id(tramo):
        check_keys(data, _REQUIRED_KEYS, allowed, where)
        raise InvalidReviewFile(f"{where}: tramo no cumple el formato de id de tramo")
    assert isinstance(tramo, str)  # garantizado por is_tramo_id
    if not is_tramo_id(indicio):
        check_keys(data, _REQUIRED_KEYS, allowed, tramo)
        raise InvalidReviewFile(f"{tramo}: indicio no cumple el formato de id")
    assert isinstance(indicio, str)
    check_keys(data, _REQUIRED_KEYS, allowed, tramo)
    review = data["review"]
    if not isinstance(review, str) or review not in _REVIEW_STATES:
        raise InvalidReviewFile(
            f"{tramo}: review no reconocido (válidos: {', '.join(_REVIEW_STATES)})"
        )
    reviewed_by = optional_text(data, "reviewed_by", tramo)
    if reviewed_by != reviewer:
        raise InvalidReviewFile(f"{tramo}: reviewed_by no coincide con el nombre del fichero")
    reviewed_at_raw = optional_text(data, "reviewed_at", tramo)
    if reviewed_at_raw is None:
        raise InvalidReviewFile(f"{tramo}: reviewed_at debe ser texto")
    try:
        reviewed_at = datetime.fromisoformat(reviewed_at_raw)
    except ValueError as exc:
        raise InvalidReviewFile(f"{tramo}: reviewed_at no es un instante ISO 8601") from exc
    qualifiers = data.get("calificativos", [])
    if not isinstance(qualifiers, list) or not all(isinstance(q, str) for q in qualifiers):
        raise InvalidReviewFile(f"{tramo}: calificativos debe ser una lista de textos")
    if "calificativos" in data and not qualifiers:
        raise InvalidReviewFile(f"{tramo}: calificativos no puede ir vacía")
    reason = data.get("motivo")
    if "motivo" in data and not isinstance(reason, str):
        raise InvalidReviewFile(f"{tramo}: motivo debe ser un texto")
    try:
        return IndicioReview(
            tramo_id=tramo,
            indicio=indicio,
            status=_REVIEW_STATES[review],
            reviewed_by=reviewed_by,
            reviewed_at=reviewed_at,
            indicio_sha256=optional_text(data, "huella_sha256", tramo),
            review_note=optional_text(data, "review_note", tramo),
            qualifiers=cast(tuple[IndicioQualifier, ...], tuple(qualifiers)),
            rejection_reason=cast(IndicioRejectionReason | None, reason),
        )
    except InvalidIndicioReviewError as exc:
        raise InvalidReviewFile(str(exc)) from exc


def parse_indicio_reviews(
    text: str, municipality_code: str, reviewer: str
) -> tuple[IndicioReview, ...]:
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
        if review.tramo_id in seen:
            raise InvalidReviewFile(f"{review.tramo_id}: tramo repetido en el fichero")
        seen.add(review.tramo_id)
    return reviews


def _read(path: Path, shown: str) -> str:
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise IndicioReviewFileError(str(path), f"{shown}: no es UTF-8") from exc
    except OSError as exc:
        raise IndicioReviewFileError(str(path), f"{shown}: no se puede leer") from exc


class CuratedIndicioReviewFiles:
    """Implementa `IndicioReviewSource` sobre `<root>/<ine>/revisiones/<usuario>.json` y el
    `revisoras.json` de los candidatos (`roster_path`)."""

    def __init__(self, root: Path, roster_path: Path) -> None:
        self._root = root
        self._roster_path = roster_path

    def reviewers_directory(self, municipality_code: str) -> Path:
        return self._root / municipality_code / REVIEWERS_DIRECTORY

    def reviews(self, municipality_code: str) -> IndicioReviewSet:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError("código INE de 5 dígitos esperado")
        reviews = self._by_reviewer(municipality_code)
        try:
            transfers = read_transfers(
                self._root / municipality_code, "indicios", municipality_code
            )
            unmatched = read_no_transfers(
                self._root / municipality_code, "indicios", municipality_code
            )
        except ReviewTransferFileError as exc:
            raise IndicioReviewFileError(exc.path, exc.detail) from exc
        return IndicioReviewSet(reviews, self._roster(), transfers, unmatched)

    def _roster(self) -> ReviewerRoster:
        path = self._roster_path
        if not path.is_file():
            return TRANSITION
        try:
            return parse_roster(_read(path, path.name))
        except InvalidReviewFile as exc:
            raise IndicioReviewFileError(str(path), f"{path.name}: {exc}") from exc

    def _by_reviewer(self, municipality_code: str) -> tuple[IndicioReview, ...]:
        directory = self.reviewers_directory(municipality_code)
        if not directory.is_dir():
            return ()
        entries = sorted(directory.iterdir(), key=lambda p: p.name)
        for entry in entries:
            # El nombre puede ser el valor rechazado: el mensaje no lo repite.
            if not entry.is_file() or entry.suffix != ".json" or not is_github_user(entry.stem):
                raise IndicioReviewFileError(
                    str(directory), f"{REVIEWERS_DIRECTORY}/: un fichero no se llama <usuario>.json"
                )
        files: set[str] = set()
        found: list[IndicioReview] = []
        for entry in entries:
            shown = f"{REVIEWERS_DIRECTORY}/{entry.name}"
            reviewer = github_user_key(entry.stem)
            if reviewer in files:
                raise IndicioReviewFileError(
                    str(directory), f"{REVIEWERS_DIRECTORY}/: dos ficheros de la misma revisora"
                )
            files.add(reviewer)
            try:
                found.extend(
                    parse_indicio_reviews(_read(entry, shown), municipality_code, entry.stem)
                )
            except InvalidReviewFile as exc:
                raise IndicioReviewFileError(str(entry), f"{shown}: {exc}") from exc
        return tuple(found)

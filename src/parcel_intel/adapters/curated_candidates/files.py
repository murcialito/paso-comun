"""Lectura estricta de las revisiones humanas de candidatos a corte — historia #168,
ADR 0047.

`<root>/<ine>/revision.json` (por defecto `curated/candidatos/`) es entrada humana
versionada en un repo **público**. Formato cerrado:

    {"municipio": "28043",
     "revisiones": [{"candidate_id": "<16 hex>", "review": "aprobado",
                     "reviewed_by": "<usuario de GitHub>",
                     "reviewed_at": "2026-11-28T10:00:00+01:00",
                     "candidate_sha256": "<64 hex>", "review_note": "opcional"}]}

Doble revisión (historia #237): cada revisora escribe además
`<root>/<ine>/revisiones/<usuario>.json` con el mismo formato (solo `aprobado` o
`rechazado`, `reviewed_by` igual al nombre del fichero), y `<root>/revisoras.json`
declara las revisoras activas:

    {"revisoras": ["<usuario>", ...], "vigente_desde": "AAAA-MM-DD"}

Cualquier clave, valor o texto fuera de lo declarado rechaza el fichero entero.
Con stdlib `json`, no pydantic: sus errores repiten el valor de entrada, y aquí
ningún mensaje puede repetirlo (podría ser una referencia catastral o un nombre).
Los traslados de `<root>/<ine>/traslados/` (historia #847, ADR 0148) entran en el set.
Los mensajes solo nombran campos, posiciones («revisión 3») y `candidate_id` ya
validados; las claves desconocidas se cuentan sin nombrarlas.
"""

import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import cast

from parcel_intel.adapters.curated_candidates.transfers import read_no_transfers, read_transfers
from parcel_intel.domain.candidate_review import (
    TRANSITION,
    CandidateQualifier,
    CandidateReview,
    CandidateReviewSet,
    InvalidCandidateReviewError,
    ReviewerRoster,
    ReviewOrigin,
    is_candidate_id,
)
from parcel_intel.domain.historic_trail import ReviewStatus
from parcel_intel.domain.human_review import github_user_key, is_github_user
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.ports.errors import CandidateReviewFileError, ReviewTransferFileError

FILE_NAME = "revision.json"
REVIEWERS_DIRECTORY = "revisiones"
ROSTER_FILE_NAME = "revisoras.json"

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_TOP_KEYS = frozenset({"municipio", "revisiones"})
_ROSTER_KEYS = frozenset({"revisoras", "vigente_desde"})
_REQUIRED_KEYS = frozenset({"candidate_id", "review"})
_OPTIONAL_KEYS = frozenset({"reviewed_by", "reviewed_at", "candidate_sha256", "review_note"})
# Solo en `revisiones/<usuario>.json` (#839, ADR 0156); en `revision.json` es desconocida.
_QUALIFIERS_KEY = "calificativos"
_REVIEW_STATES: dict[str, ReviewStatus] = {
    "propuesto": "proposed",
    "aprobado": "approved",
    "rechazado": "rejected",
}


class _Invalid(Exception):
    """Motivo de rechazo, ya sin valores; se convierte en `CandidateReviewFileError`."""


def _object(value: object, what: str) -> dict[str, object]:
    if not isinstance(value, dict) or not all(isinstance(k, str) for k in value):
        raise _Invalid(f"{what} debe ser un objeto JSON")
    return {str(k): v for k, v in value.items()}


def _check_keys(
    data: dict[str, object], required: frozenset[str], allowed: frozenset[str], what: str
) -> None:
    missing = sorted(required - set(data))
    unknown = len(set(data) - allowed)
    if missing or unknown:
        parts = []
        if missing:
            parts.append(f"faltan {', '.join(missing)}")
        if unknown:
            parts.append(f"{unknown} claves desconocidas")
        raise _Invalid(f"{what}: {'; '.join(parts)}")


def _optional_text(data: dict[str, object], key: str, where: str) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise _Invalid(f"{where}: {key} debe ser texto")
    return value


def _parse_review(
    raw: object, position: int, origin: ReviewOrigin = "heredada", reviewer: str | None = None
) -> CandidateReview:
    where = f"revisión {position}"
    data = _object(raw, where)
    allowed = _REQUIRED_KEYS | _OPTIONAL_KEYS
    if origin == "por_revisora":
        allowed = allowed | {_QUALIFIERS_KEY}
    candidate_id = data.get("candidate_id")
    if not is_candidate_id(candidate_id):
        _check_keys(data, _REQUIRED_KEYS, allowed, where)
        raise _Invalid(f"{where}: candidate_id no cumple ^[0-9a-f]{{16}}$")
    assert isinstance(candidate_id, str)  # garantizado por is_candidate_id
    _check_keys(data, _REQUIRED_KEYS, allowed, candidate_id)
    review = data["review"]
    if not isinstance(review, str) or review not in _REVIEW_STATES:
        raise _Invalid(
            f"{candidate_id}: review no reconocido (válidos: {', '.join(_REVIEW_STATES)})"
        )
    if origin == "por_revisora" and review == "propuesto":
        raise _Invalid(f"{candidate_id}: una revisión por revisora no puede ser propuesto")
    reviewed_by = _optional_text(data, "reviewed_by", candidate_id)
    if reviewer is not None and reviewed_by is not None and reviewed_by != reviewer:
        raise _Invalid(f"{candidate_id}: reviewed_by no coincide con el nombre del fichero")
    reviewed_at_raw = _optional_text(data, "reviewed_at", candidate_id)
    reviewed_at: datetime | None = None
    if reviewed_at_raw is not None:
        try:
            reviewed_at = datetime.fromisoformat(reviewed_at_raw)
        except ValueError as exc:
            raise _Invalid(f"{candidate_id}: reviewed_at no es un instante ISO 8601") from exc
    try:
        return CandidateReview(
            candidate_id=candidate_id,
            status=_REVIEW_STATES[review],
            reviewed_by=reviewed_by,
            reviewed_at=reviewed_at,
            review_note=_optional_text(data, "review_note", candidate_id),
            candidate_sha256=_optional_text(data, "candidate_sha256", candidate_id),
            origin=origin,
            qualifiers=_qualifiers(data, candidate_id),
        )
    except InvalidCandidateReviewError as exc:
        raise _Invalid(str(exc)) from exc


def _qualifiers(data: dict[str, object], where: str) -> tuple[CandidateQualifier, ...]:
    """`calificativos` opcional (#839): presente, lista no vacía de textos; el dominio valida
    la lista cerrada, el orden, los repetidos y que vaya con un rechazo. Sin valores."""
    if _QUALIFIERS_KEY not in data:
        return ()
    raw = data[_QUALIFIERS_KEY]
    if not isinstance(raw, list) or not raw or not all(isinstance(q, str) for q in raw):
        raise _Invalid(f"{where}: calificativos debe ser una lista de textos no vacía")
    return cast(tuple[CandidateQualifier, ...], tuple(raw))


def _load(text: str) -> object:
    """Comprobación previa sobre el texto entero y `json.loads`, sin repetir valores."""
    if CADASTRAL_REFERENCE_RE.search(text) or PARCEL_LOCATOR_RE.search(text):
        raise _Invalid("contiene una referencia catastral o un localizador de parcela")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise _Invalid(f"no es JSON válido (línea {exc.lineno}, columna {exc.colno})") from exc


def _parse_document(
    text: str, municipality_code: str, origin: ReviewOrigin, reviewer: str | None
) -> tuple[CandidateReview, ...]:
    top = _object(_load(text), "el documento")
    _check_keys(top, _TOP_KEYS, _TOP_KEYS, "el documento")
    if top["municipio"] != municipality_code:
        raise _Invalid("municipio no coincide con el directorio")
    revisions = top["revisiones"]
    if not isinstance(revisions, list):
        raise _Invalid("revisiones debe ser una lista")
    reviews = [
        _parse_review(raw, position, origin, reviewer)
        for position, raw in enumerate(revisions, start=1)
    ]
    seen: set[str] = set()
    for review in reviews:
        if review.candidate_id in seen:
            raise _Invalid(f"{review.candidate_id}: candidate_id repetido")
        seen.add(review.candidate_id)
    return tuple(reviews)


def parse_reviewer_reviews(
    text: str, municipality_code: str, reviewer: str
) -> tuple[CandidateReview, ...]:
    """Valida el texto completo de un `revisiones/<usuario>.json` (#237): mismo formato
    que `revision.json`, pero `review` solo `aprobado` o `rechazado`, `reviewed_by`
    obligatorio e idéntico a `reviewer` (el nombre del fichero) y origen `por_revisora`.
    Lanza `_Invalid` con el motivo."""
    return _parse_document(text, municipality_code, "por_revisora", reviewer)


def parse_roster(text: str) -> ReviewerRoster:
    """Valida el texto completo de `revisoras.json` (#237):
    `{"revisoras": ["<usuario>", ...], "vigente_desde": "AAAA-MM-DD"}`. Lanza `_Invalid`."""
    top = _object(_load(text), "el documento")
    _check_keys(top, _ROSTER_KEYS, _ROSTER_KEYS, "el documento")
    reviewers = top["revisoras"]
    if not isinstance(reviewers, list):
        raise _Invalid("revisoras debe ser una lista")
    since = top["vigente_desde"]
    try:
        if not isinstance(since, str) or len(since) != 10:
            raise ValueError
        effective_from = date.fromisoformat(since)
    except ValueError as exc:
        raise _Invalid("vigente_desde no es una fecha ISO (AAAA-MM-DD)") from exc
    try:
        return ReviewerRoster(tuple(reviewers), effective_from)
    except InvalidCandidateReviewError as exc:
        raise _Invalid(str(exc)) from exc


def parse_reviews(text: str, municipality_code: str) -> tuple[CandidateReview, ...]:
    """Valida el texto completo de un `revision.json`; lanza `_Invalid` con el motivo."""
    return _parse_document(text, municipality_code, "heredada", None)


# Piezas que reutiliza `adapters/curated_strips` (historia #534): el mismo lector estricto y
# el mismo `revisoras.json`, sin repetir código ni dejar que diverjan.
InvalidReviewFile = _Invalid
object_of = _object
check_keys = _check_keys
optional_text = _optional_text
load_json = _load


def _read(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CandidateReviewFileError(str(path), "no es UTF-8") from exc
    except OSError as exc:
        raise CandidateReviewFileError(str(path), "no se puede leer") from exc


class CuratedCandidateReviewFiles:
    """Implementa `CandidateReviewSource` sobre `<root>/revisoras.json`,
    `<root>/<ine>/revision.json` y `<root>/<ine>/revisiones/<usuario>.json` (#168, #237)."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def path(self, municipality_code: str) -> Path:
        return self._root / municipality_code / FILE_NAME

    def roster_path(self) -> Path:
        return self._root / ROSTER_FILE_NAME

    def reviewers_directory(self, municipality_code: str) -> Path:
        return self._root / municipality_code / REVIEWERS_DIRECTORY

    def reviews(self, municipality_code: str) -> CandidateReviewSet:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError("código INE de 5 dígitos esperado")
        roster = self._roster()
        inherited = self._inherited(municipality_code)
        by_reviewer = self._by_reviewer(municipality_code, inherited)
        try:
            transfers = read_transfers(
                self._root / municipality_code, "candidatos", municipality_code
            )
            unmatched = read_no_transfers(
                self._root / municipality_code, "candidatos", municipality_code
            )
        except ReviewTransferFileError as exc:
            raise CandidateReviewFileError(exc.path, exc.detail) from exc
        return CandidateReviewSet(inherited + by_reviewer, roster, transfers, unmatched)

    def _roster(self) -> ReviewerRoster:
        path = self.roster_path()
        if not path.is_file():
            return TRANSITION
        try:
            return parse_roster(_read(path))
        except _Invalid as exc:
            raise CandidateReviewFileError(str(path), str(exc)) from exc

    def _inherited(self, municipality_code: str) -> tuple[CandidateReview, ...]:
        path = self.path(municipality_code)
        if not path.is_file():
            return ()
        try:
            return parse_reviews(_read(path), municipality_code)
        except _Invalid as exc:
            raise CandidateReviewFileError(str(path), str(exc)) from exc

    def _by_reviewer(
        self, municipality_code: str, inherited: tuple[CandidateReview, ...]
    ) -> tuple[CandidateReview, ...]:
        directory = self.reviewers_directory(municipality_code)
        if not directory.is_dir():
            return ()
        entries = sorted(directory.iterdir(), key=lambda p: p.name)
        for entry in entries:
            # El nombre puede ser el valor rechazado: el mensaje lleva el directorio (CA14).
            if not entry.is_file() or entry.suffix != ".json" or not is_github_user(entry.stem):
                raise CandidateReviewFileError(
                    str(directory), "un fichero de revisiones/ no se llama <usuario>.json"
                )
        # (candidate_id, revisora) de cada revisión ya leída: una persona revisa un
        # candidato una sola vez, también entre revision.json y revisiones/ (CA8).
        seen = {
            (r.candidate_id, github_user_key(r.reviewed_by))
            for r in inherited
            if r.reviewed_by is not None
        }
        files: set[str] = set()
        found: list[CandidateReview] = []
        for entry in entries:
            try:
                reviews = parse_reviewer_reviews(_read(entry), municipality_code, entry.stem)
            except _Invalid as exc:
                raise CandidateReviewFileError(str(entry), str(exc)) from exc
            reviewer = github_user_key(entry.stem)
            for review in reviews:
                if (review.candidate_id, reviewer) in seen:
                    raise CandidateReviewFileError(
                        str(entry),
                        f"{review.candidate_id}: reviewed_by repetido para el mismo candidato",
                    )
                seen.add((review.candidate_id, reviewer))
            if reviewer in files:
                raise CandidateReviewFileError(str(directory), "dos ficheros de la misma revisora")
            files.add(reviewer)
            found.extend(reviews)
        return tuple(found)

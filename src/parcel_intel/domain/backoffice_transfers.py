"""Decisiones trasladadas del despliegue del backoffice al Worker (historia #942, ADR 0164).

`trasladar-revisiones` (ADR 0148) deja en `curated/` los traslados de revisiones y comprobaciones
de campo; los lectores de `curated/` los resuelven con `transferred_*`. El Worker solo ve R2 y el
`indice.json` desplegado, así que la preparación calcula aquí, con esas mismas funciones, las
copias que llegan a cada elemento del índice y las deja en `public/traslados/<colección>/<ine>.json`
(`traslados_backoffice@1`), una ruta que el Worker reserva y no sirve al navegador.

El fichero lleva alias y decisiones de otras revisoras, pero ninguna nota ni texto libre. Importa
`indicio_review`, `candidate_review`, `field_check` y `review_transfer`, nunca `indicio_package` ni
`evidence_package` (ciclo, lección de #847). Solo stdlib.
"""

import json
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final, Literal

from parcel_intel.domain.candidate_review import (
    CANDIDATE_QUALIFIERS,
    CandidateReview,
    CandidateReviewSet,
    InvalidCandidateReviewError,
    transferred_candidate_reviews,
)
from parcel_intel.domain.field_check import (
    FIELD_RESULTS,
    FieldCheck,
    FieldCheckSet,
    InvalidFieldCheckError,
    transferred_field_checks,
)
from parcel_intel.domain.human_review import GITHUB_USER_RE, github_user_key
from parcel_intel.domain.indicio_review import (
    INDICIO_QUALIFIERS,
    IndicioReview,
    IndicioReviewSet,
    InvalidIndicioReviewError,
    transferred_indicio_reviews,
)
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.review_transfer import (
    TRAMO_ID_RE,
    ReviewTransfer,
    TransferCollection,
    is_candidate_id,
    is_sha256,
    transfer_problem,
)

BACKOFFICE_TRANSFERS_SCHEMA: Final = "traslados_backoffice@1"
BACKOFFICE_TRANSFERS_MAX_BYTES: Final = 2_000_000
BACKOFFICE_TRANSFERS_DIRECTORY: Final = "traslados"

# Mensajes fijos (CA3): sin ids, huellas ni alias.
BAD_STATE: Final = "traslados: una decisión trasladada no es aprobada ni rechazada"
NO_INSTANT: Final = "traslados: una copia trasladada no tiene instante"
BAD_COPY: Final = "traslados: una copia trasladada no es válida"
UNREADABLE: Final = "traslados: los ficheros de revisiones no se pueden leer"

_MUNICIPALITY_RE: Final = re.compile(r"[0-9]{5}")
_INSTANT_RE: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
_MONTH_RE: Final = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")
_DECISIONS: Final = ("aprobado", "rechazado")

_DOCUMENT_KEYS: Final = ("esquema", "municipio", "coleccion", "decisiones", "campo")
_DECISION_KEYS: Final = ("id", "sha", "revisora", "decision", "decidido_en", "origen")
_FIELD_KEYS: Final = ("id", "sha", "revisora", "resultado", "mes", "registrado_en", "origen")
_ORIGIN_KEYS: Final = ("id", "sha")


class InvalidBackofficeTransferError(ValueError):
    """Una copia trasladada no se puede llevar al despliegue. Mensaje fijo, sin valores."""


@dataclass(frozen=True)
class CarriedDecision:
    element_id: str  # id de destino (tramo_id / candidate_id)
    fingerprint: str  # huella de destino del traslado (la de la copia)
    reviewer: str  # alias
    decision: Literal["aprobado", "rechazado"]
    decided_at: datetime  # UTC, al segundo
    origin_id: str  # id de la revisión raíz (donde está en R2)
    origin_fingerprint: str  # huella de la raíz
    qualifiers: tuple[str, ...] = ()


@dataclass(frozen=True)
class CarriedFieldCheck:
    element_id: str
    fingerprint: str
    reviewer: str
    result: str
    month: str
    registered_at: datetime
    origin_id: str
    origin_fingerprint: str


@dataclass(frozen=True)
class BackofficeTransfers:
    collection: TransferCollection
    municipality_code: str
    decisions: tuple[CarriedDecision, ...]
    field_checks: tuple[CarriedFieldCheck, ...]

    def is_empty(self) -> bool:
        return not self.decisions and not self.field_checks


def index_fingerprints(
    index: Mapping[str, object], collection: TransferCollection
) -> dict[str, tuple[str, str | None]]:
    """Del `indice.json` de paquetes: id → (huella, indicio). En candidatos el indicio es None."""
    entries = index.get(collection)
    if not isinstance(entries, list):
        return {}
    id_key, sha_key = (
        ("tramo_id", "tramo_sha256")
        if collection == "indicios"
        else ("candidate_id", "candidate_sha256")
    )
    found: dict[str, tuple[str, str | None]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        element, sha = entry.get(id_key), entry.get(sha_key)
        if not isinstance(element, str) or not isinstance(sha, str):
            continue
        indicio = entry.get("indicio") if collection == "indicios" else None
        found[element] = (sha, indicio if isinstance(indicio, str) else None)
    return found


def _instant(value: datetime | None) -> datetime:
    if value is None:
        raise InvalidBackofficeTransferError(NO_INSTANT)
    return value.astimezone(UTC).replace(microsecond=0)


def _origin_sha(
    root_sha: str | None, root_id: str, transfers: Sequence[ReviewTransfer], collection: str
) -> str:
    """La huella de la raíz; si la revisión no la lleva (un rechazo puede no llevarla), la del
    origen del primer traslado que parte de ella."""
    if root_sha is not None:
        return root_sha
    for transfer in transfers:
        if transfer.collection == collection and transfer.origin_id == root_id:
            return transfer.origin_fingerprint
    raise InvalidBackofficeTransferError(BAD_STATE)


def _decision(status: str) -> Literal["aprobado", "rechazado"]:
    if status == "approved":
        return "aprobado"
    if status == "rejected":
        return "rechazado"
    raise InvalidBackofficeTransferError(BAD_STATE)


def _sorted_decisions(items: Sequence[CarriedDecision]) -> tuple[CarriedDecision, ...]:
    return tuple(
        sorted(items, key=lambda i: (i.element_id, github_user_key(i.reviewer), i.decided_at))
    )


def carried_indicio_decisions(
    reviews: IndicioReviewSet, present: Collection[str]
) -> tuple[CarriedDecision, ...]:
    """Copias de revisiones de indicios que llegan a un tramo presente (ADR 0164 §1)."""
    found: list[CarriedDecision] = []
    try:
        arrived = transferred_indicio_reviews(reviews)
    except InvalidIndicioReviewError as error:
        raise InvalidBackofficeTransferError(BAD_COPY) from error
    for target, pairs in arrived.items():
        if target not in present:
            continue
        for copy, root in pairs:
            found.append(_indicio_decision(copy, root, reviews.transfers))
    return _sorted_decisions(found)


def _indicio_decision(
    copy: IndicioReview, root: IndicioReview, transfers: Sequence[ReviewTransfer]
) -> CarriedDecision:
    assert copy.indicio_sha256 is not None  # `_move` pone la huella de destino
    return CarriedDecision(
        element_id=copy.tramo_id,
        fingerprint=copy.indicio_sha256,
        reviewer=copy.reviewed_by,
        decision=_decision(copy.status),
        decided_at=_instant(copy.reviewed_at),
        origin_id=root.tramo_id,
        origin_fingerprint=_origin_sha(root.indicio_sha256, root.tramo_id, transfers, "indicios"),
        qualifiers=tuple(copy.qualifiers),
    )


def carried_candidate_decisions(
    reviews: CandidateReviewSet, present: Collection[str]
) -> tuple[CarriedDecision, ...]:
    """Copias de revisiones de candidatos que llegan a un candidato presente."""
    found: list[CarriedDecision] = []
    try:
        arrived = transferred_candidate_reviews(reviews)
    except InvalidCandidateReviewError as error:
        raise InvalidBackofficeTransferError(BAD_COPY) from error
    for target, pairs in arrived.items():
        if target not in present:
            continue
        for copy, root in pairs:
            found.append(_candidate_decision(copy, root, reviews.transfers))
    return _sorted_decisions(found)


def _candidate_decision(
    copy: CandidateReview, root: CandidateReview, transfers: Sequence[ReviewTransfer]
) -> CarriedDecision:
    if copy.reviewed_by is None or copy.candidate_sha256 is None:
        raise InvalidBackofficeTransferError(BAD_STATE)
    return CarriedDecision(
        element_id=copy.candidate_id,
        fingerprint=copy.candidate_sha256,
        reviewer=copy.reviewed_by,
        decision=_decision(copy.status),
        decided_at=_instant(copy.reviewed_at),
        origin_id=root.candidate_id,
        origin_fingerprint=_origin_sha(
            root.candidate_sha256, root.candidate_id, transfers, "candidatos"
        ),
        qualifiers=tuple(copy.qualifiers),
    )


def carried_field_checks(
    checks: FieldCheckSet, collection: TransferCollection, present: Collection[str]
) -> tuple[CarriedFieldCheck, ...]:
    """Copias de comprobaciones de campo de la colección que llegan a un elemento presente."""
    found: list[CarriedFieldCheck] = []
    try:
        arrived = transferred_field_checks(checks)
    except InvalidFieldCheckError as error:
        raise InvalidBackofficeTransferError(BAD_COPY) from error
    for (kind, target), pairs in arrived.items():
        if kind != collection or target not in present:
            continue
        for copy, root in pairs:
            found.append(_field_check(copy, root))
    return tuple(
        sorted(
            found,
            key=lambda i: (i.element_id, github_user_key(i.reviewer), i.registered_at),
        )
    )


def _field_check(copy: FieldCheck, root: FieldCheck) -> CarriedFieldCheck:
    return CarriedFieldCheck(
        element_id=copy.element_id,
        fingerprint=copy.fingerprint,
        reviewer=copy.checked_by,
        result=copy.result,
        month=copy.month,
        registered_at=_instant(copy.registered_at),
        origin_id=root.element_id,
        origin_fingerprint=root.fingerprint,
    )


def backoffice_transfers_problem(
    transfers: Sequence[ReviewTransfer],
    present: Mapping[str, str | None],
    origins_with_data: Collection[str],
    listed: Collection[str] = (),
) -> str | None:
    """Motivo fijo por el que los traslados no valen ante el índice desplegado (CA3), o None.
    Envuelve `transfer_problem`, la misma comprobación que la publicación."""
    return transfer_problem(transfers, present, origins_with_data, listed)


def _instant_text(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def backoffice_transfers_document(value: BackofficeTransfers) -> dict[str, object]:
    """El documento `traslados_backoffice@1` de un municipio y una colección."""
    decisions: list[dict[str, object]] = []
    for item in value.decisions:
        entry: dict[str, object] = {
            "id": item.element_id,
            "sha": item.fingerprint,
            "revisora": item.reviewer,
            "decision": item.decision,
            "decidido_en": _instant_text(item.decided_at),
            "origen": {"id": item.origin_id, "sha": item.origin_fingerprint},
        }
        if item.qualifiers:
            entry["calificativos"] = list(item.qualifiers)
        decisions.append(entry)
    checks: list[dict[str, object]] = [
        {
            "id": item.element_id,
            "sha": item.fingerprint,
            "revisora": item.reviewer,
            "resultado": item.result,
            "mes": item.month,
            "registrado_en": _instant_text(item.registered_at),
            "origen": {"id": item.origin_id, "sha": item.origin_fingerprint},
        }
        for item in value.field_checks
    ]
    return {
        "esquema": BACKOFFICE_TRANSFERS_SCHEMA,
        "municipio": value.municipality_code,
        "coleccion": value.collection,
        "decisiones": decisions,
        "campo": checks,
    }


# --- Barrera --------------------------------------------------------------------------------


def _is_id(collection: str, value: object) -> bool:
    if collection == "indicios":
        return isinstance(value, str) and TRAMO_ID_RE.fullmatch(value) is not None
    return is_candidate_id(value)


def _keys_problems(
    value: Mapping[str, object], keys: Sequence[str], path: str, optional: Sequence[str] = ()
) -> list[str]:
    problems = [f"{path}.{key}: falta" for key in keys if key not in value]
    problems += [
        f"{path}.{key}: clave no permitida"
        for key in sorted(map(str, value))
        if key not in keys and key not in optional
    ]
    return problems


def _origin_problems(value: object, collection: str, path: str) -> list[str]:
    if not isinstance(value, dict):
        return [f"{path}: debe ser un objeto"]
    problems = _keys_problems(value, _ORIGIN_KEYS, path)
    if "id" in value and not _is_id(collection, value["id"]):
        problems.append(f"{path}.id: no cumple el formato de id de la colección")
    if "sha" in value and not is_sha256(value["sha"]):
        problems.append(f"{path}.sha: debe ser 64 hex minúsculas")
    return problems


def _common_problems(
    entry: Mapping[str, object], collection: str, instant_key: str, path: str
) -> list[str]:
    problems: list[str] = []
    if "id" in entry and not _is_id(collection, entry["id"]):
        problems.append(f"{path}.id: no cumple el formato de id de la colección")
    if "sha" in entry and not is_sha256(entry["sha"]):
        problems.append(f"{path}.sha: debe ser 64 hex minúsculas")
    alias = entry.get("revisora")
    if "revisora" in entry and not (
        isinstance(alias, str) and GITHUB_USER_RE.fullmatch(alias) is not None
    ):
        problems.append(f"{path}.revisora: no cumple el patrón de usuario")
    instant = entry.get(instant_key)
    if instant_key in entry and not (
        isinstance(instant, str) and _INSTANT_RE.fullmatch(instant) is not None
    ):
        problems.append(f"{path}.{instant_key}: debe ser AAAA-MM-DDTHH:MM:SSZ")
    if "origen" in entry:
        problems += _origin_problems(entry["origen"], collection, f"{path}.origen")
    return problems


def _decision_problems(entry: object, collection: str, path: str) -> list[str]:
    if not isinstance(entry, dict):
        return [f"{path}: debe ser un objeto"]
    problems = _keys_problems(entry, _DECISION_KEYS, path, optional=("calificativos",))
    problems += _common_problems(entry, collection, "decidido_en", path)
    if "decision" in entry and entry["decision"] not in _DECISIONS:
        problems.append(f"{path}.decision: valor fuera de la lista cerrada")
    if "calificativos" in entry:
        allowed = INDICIO_QUALIFIERS if collection == "indicios" else CANDIDATE_QUALIFIERS
        found = entry["calificativos"]
        if not isinstance(found, list) or not found:
            problems.append(f"{path}.calificativos: debe ser una lista no vacía")
        else:
            for position, item in enumerate(found):
                if not isinstance(item, str) or item not in allowed:
                    problems.append(f"{path}.calificativos[{position}]: fuera de la lista cerrada")
    return problems


def _field_problems(entry: object, collection: str, path: str) -> list[str]:
    if not isinstance(entry, dict):
        return [f"{path}: debe ser un objeto"]
    problems = _keys_problems(entry, _FIELD_KEYS, path)
    problems += _common_problems(entry, collection, "registrado_en", path)
    if "resultado" in entry and entry["resultado"] not in FIELD_RESULTS:
        problems.append(f"{path}.resultado: valor fuera de la lista cerrada")
    month = entry.get("mes")
    if "mes" in entry and not (isinstance(month, str) and _MONTH_RE.fullmatch(month) is not None):
        problems.append(f"{path}.mes: debe ser AAAA-MM")
    return problems


def _text_problems(value: object, path: str) -> list[str]:
    """Ningún `@` fuera de `esquema`, ninguna referencia catastral ni localizador de parcela."""
    problems: list[str] = []
    if isinstance(value, str):
        if "@" in value:
            problems.append(f"{path}: lleva una arroba")
        if CADASTRAL_REFERENCE_RE.search(value) is not None:
            problems.append(f"{path}: tiene la forma de una referencia catastral")
        if PARCEL_LOCATOR_RE.search(value) is not None:
            problems.append(f"{path}: lleva un localizador de parcela")
    elif isinstance(value, dict):
        for key, item in value.items():
            problems += _text_problems(item, f"{path}.{key}")
    elif isinstance(value, list):
        for position, item in enumerate(value):
            problems += _text_problems(item, f"{path}[{position}]")
    return problems


def backoffice_transfers_problems(document: Mapping[str, object]) -> list[str]:
    """Barrera de lista blanca antes de escribir (CA4). Cada problema nombra la ruta de la clave,
    nunca el valor. Vacío = vale."""
    problems = _keys_problems(document, _DOCUMENT_KEYS, "$")
    if document.get("esquema") != BACKOFFICE_TRANSFERS_SCHEMA:
        problems.append("$.esquema: debe ser traslados_backoffice@1")
    municipality = document.get("municipio")
    if not (isinstance(municipality, str) and _MUNICIPALITY_RE.fullmatch(municipality)):
        problems.append("$.municipio: debe ser un código INE de 5 dígitos")
    collection = document.get("coleccion")
    if collection not in ("indicios", "candidatos"):
        problems.append("$.coleccion: debe ser indicios o candidatos")
        collection = "candidatos"
    assert isinstance(collection, str)
    lists: dict[str, list[object]] = {}
    for key, check in (("decisiones", _decision_problems), ("campo", _field_problems)):
        found = document.get(key)
        if not isinstance(found, list):
            if key in document:
                problems.append(f"$.{key}: debe ser una lista")
            continue
        lists[key] = found
        for position, entry in enumerate(found):
            problems += check(entry, collection, f"$.{key}[{position}]")
    if lists and not any(lists.values()):
        problems.append("$: sin copias que llevar")
    for key, value in document.items():
        if key != "esquema":
            problems += _text_problems(value, f"$.{key}")
    size = len(
        (
            json.dumps(
                document, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str
            )
            + "\n"
        ).encode("utf-8")
    )
    if size > BACKOFFICE_TRANSFERS_MAX_BYTES:
        problems.append(
            f"$: pesa {size} bytes, por encima del tope de {BACKOFFICE_TRANSFERS_MAX_BYTES}"
        )
    return problems

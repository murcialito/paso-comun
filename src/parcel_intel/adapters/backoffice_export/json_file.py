"""Lectura estricta de una exportación `exportacion@1` del backoffice — historia #418,
ADR 0089 §5 y ADR 0094.

El fundador descarga `GET /api/exportar` a `data/raw/backoffice/` (fuera de git) y
`importar-decisiones` la lee aquí. Formato cerrado:

    {"esquema": "exportacion@1", "municipio": "28043", "exportado_en": "AAAA-MM-DDTHH:MM:SSZ",
     "regimen": "doble" | "transicion",
     "decisiones": [{"candidate_id", "candidate_sha256", "decision", "revisora",
                     "decidido_en", "decision_id", "modalidad"} + opcional "calificativos"],
     "resumen": {"candidatos_con_decisiones", "candidatos_exportados", "decisiones_exportadas",
                 "no_exportados": {<motivo>: <entero>, ...}}}

Todo se comprueba sobre el fichero entero antes de construir nada; cualquier desviación lo
rechaza entero. Con stdlib `json`, no pydantic: sus errores repiten la entrada, y aquí
ningún mensaje puede repetirla (podría ser una nota, un correo o una referencia). Los
mensajes solo nombran campos y posiciones («decisión 3»); las claves desconocidas se cuentan
sin nombrarlas.

`calificativos` (#839, ADR 0156) es la única clave opcional de una decisión: lista no vacía de
`CANDIDATE_QUALIFIERS`, en su orden, sin repetidos y solo con `rechazado`. Las exportaciones
antiguas, sin ella, se leen igual.
"""

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import TypedDict, cast, get_args

from parcel_intel.domain.backoffice_export import (
    EXPORT_SCHEMA,
    NOT_EXPORTED_REASONS,
    BackofficeExport,
    ExportDecisionValue,
    ExportedDecision,
    ExportRegime,
    ExportSummary,
    InvalidBackofficeExportError,
    is_decision_id,
)
from parcel_intel.domain.candidate_review import (
    CandidateQualifier,
    ReviewMode,
    candidate_qualifiers_problem,
    is_candidate_id,
    is_sha256,
)
from parcel_intel.domain.human_review import is_github_user
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.ports.errors import BackofficeExportFileError

MAX_EXPORT_BYTES = 2_000_000

INSTANT_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_TOP_KEYS = frozenset({"esquema", "municipio", "exportado_en", "regimen", "decisiones", "resumen"})
_DECISION_KEYS = frozenset(
    {
        "candidate_id",
        "candidate_sha256",
        "decision",
        "revisora",
        "decidido_en",
        "decision_id",
        "modalidad",
    }
)
_OPTIONAL_DECISION_KEY = "calificativos"  # #839, ADR 0156: solo con `rechazado`
_SUMMARY_KEYS = frozenset(
    {
        "candidatos_con_decisiones",
        "candidatos_exportados",
        "decisiones_exportadas",
        "no_exportados",
    }
)
_REASON_KEYS = frozenset(NOT_EXPORTED_REASONS)


class RawDecision(TypedDict):
    candidate_id: str
    candidate_sha256: str
    decision: ExportDecisionValue
    revisora: str
    decidido_en: datetime
    decision_id: str
    modalidad: ReviewMode
    calificativos: tuple[CandidateQualifier, ...]


class RawSummary(TypedDict):
    candidatos_con_decisiones: int
    candidatos_exportados: int
    decisiones_exportadas: int
    no_exportados: tuple[tuple[str, int], ...]


class RawExport(TypedDict):
    municipio: str
    exportado_en: datetime
    regimen: ExportRegime
    decisiones: tuple[RawDecision, ...]
    resumen: RawSummary


class _Invalid(Exception):
    """Motivo de rechazo, ya sin valores."""


class _DuplicateKey(Exception):
    pass


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKey
        result[key] = value
    return result


def _object(value: object, what: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise _Invalid(f"{what} debe ser un objeto JSON")
    return cast(dict[str, object], value)


def _check_keys(data: dict[str, object], allowed: frozenset[str], what: str) -> None:
    missing = sorted(allowed - set(data))
    unknown = len(set(data) - allowed)
    if missing or unknown:
        parts = []
        if missing:
            parts.append(f"faltan {', '.join(missing)}")
        if unknown:
            parts.append(f"{unknown} claves desconocidas")
        raise _Invalid(f"{what}: {'; '.join(parts)}")


def _has_at_sign(value: object, *, top: bool = False) -> bool:
    """`@` en una clave o un texto cualquiera, salvo el valor de `esquema` (que se compara
    entero con `exportacion@1`)."""
    if isinstance(value, str):
        return "@" in value
    if isinstance(value, dict):
        for key, item in value.items():
            if "@" in key:
                return True
            if top and key == "esquema" and isinstance(item, str):
                continue
            if _has_at_sign(item):
                return True
        return False
    if isinstance(value, list):
        return any(_has_at_sign(item) for item in value)
    return False


def _instant(value: object, what: str) -> datetime:
    if not isinstance(value, str) or INSTANT_RE.fullmatch(value) is None:
        raise _Invalid(f"{what} no tiene la forma AAAA-MM-DDTHH:MM:SSZ")
    try:
        parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        raise _Invalid(f"{what} no tiene la forma AAAA-MM-DDTHH:MM:SSZ") from exc
    return parsed.replace(tzinfo=UTC)


def _count(value: object, what: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise _Invalid(f"{what} debe ser un entero >= 0")
    return value


def _decision(raw: object, position: int) -> RawDecision:
    where = f"decisión {position}"
    data = _object(raw, where)
    _check_keys(
        {k: v for k, v in data.items() if k != _OPTIONAL_DECISION_KEY}, _DECISION_KEYS, where
    )
    candidate_id = data["candidate_id"]
    if not is_candidate_id(candidate_id):
        raise _Invalid(f"{where}: candidate_id no cumple ^[0-9a-f]{{16}}$")
    sha = data["candidate_sha256"]
    if not is_sha256(sha):
        raise _Invalid(f"{where}: candidate_sha256 no son 64 hex minúsculas")
    decision = data["decision"]
    if decision not in get_args(ExportDecisionValue):
        raise _Invalid(f"{where}: decision no reconocida")
    reviewer = data["revisora"]
    if not is_github_user(reviewer):
        raise _Invalid(f"{where}: revisora no es un usuario de GitHub válido ni pc-<n>")
    decision_id = data["decision_id"]
    if not is_decision_id(decision_id):
        raise _Invalid(f"{where}: decision_id no cumple ^[0-9a-f]{{16}}$")
    mode = data["modalidad"]
    if mode not in get_args(ReviewMode):
        raise _Invalid(f"{where}: modalidad no reconocida")
    qualifiers = _qualifiers(data, decision == "rechazado", where)
    return RawDecision(
        candidate_id=cast(str, candidate_id),
        candidate_sha256=cast(str, sha),
        decision=cast(ExportDecisionValue, decision),
        revisora=cast(str, reviewer),
        decidido_en=_instant(data["decidido_en"], f"{where}: decidido_en"),
        decision_id=cast(str, decision_id),
        modalidad=cast(ReviewMode, mode),
        calificativos=qualifiers,
    )


def _qualifiers(
    data: dict[str, object], rejected: bool, where: str
) -> tuple[CandidateQualifier, ...]:
    """`calificativos` opcional (#839): lista no vacía de textos; el resto (lista cerrada,
    orden, repetidos, solo con `rechazado`) lo decide el dominio. Ausente → `()`. Motivos
    fijos, sin valores."""
    if _OPTIONAL_DECISION_KEY not in data:
        return ()
    raw = data[_OPTIONAL_DECISION_KEY]
    if not isinstance(raw, list) or not raw or not all(isinstance(q, str) for q in raw):
        raise _Invalid(f"{where}: calificativos debe ser una lista de textos no vacía")
    qualifiers = tuple(raw)
    problem = candidate_qualifiers_problem(qualifiers, rejected)
    if problem is not None:
        raise _Invalid(f"{where}: {problem}")
    return cast(tuple[CandidateQualifier, ...], qualifiers)


def _summary(raw: object) -> RawSummary:
    data = _object(raw, "resumen")
    _check_keys(data, _SUMMARY_KEYS, "resumen")
    reasons = _object(data["no_exportados"], "resumen: no_exportados")
    _check_keys(reasons, _REASON_KEYS, "resumen: no_exportados")
    return RawSummary(
        candidatos_con_decisiones=_count(
            data["candidatos_con_decisiones"], "resumen: candidatos_con_decisiones"
        ),
        candidatos_exportados=_count(
            data["candidatos_exportados"], "resumen: candidatos_exportados"
        ),
        decisiones_exportadas=_count(
            data["decisiones_exportadas"], "resumen: decisiones_exportadas"
        ),
        no_exportados=tuple(
            (reason, _count(reasons[reason], f"resumen: no_exportados.{reason}"))
            for reason in NOT_EXPORTED_REASONS
        ),
    )


def parse_export(data: bytes) -> RawExport:
    """Valida los bytes de una exportación entera y devuelve sus campos tipados; lanza
    `_Invalid` con el motivo (sin valores)."""
    if len(data) > MAX_EXPORT_BYTES:
        raise _Invalid(f"pasa de {MAX_EXPORT_BYTES} bytes")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _Invalid("no es UTF-8") from exc
    if CADASTRAL_REFERENCE_RE.search(text) or PARCEL_LOCATOR_RE.search(text):
        raise _Invalid("contiene una referencia catastral o un localizador de parcela")
    try:
        document = json.loads(text, object_pairs_hook=_no_duplicates)
    except _DuplicateKey as exc:
        raise _Invalid("una clave JSON está repetida") from exc
    except json.JSONDecodeError as exc:
        raise _Invalid(f"no es JSON válido (línea {exc.lineno}, columna {exc.colno})") from exc
    if _has_at_sign(document, top=True):
        raise _Invalid("contiene una @ (los correos no pueden llegar a curated/)")
    top = _object(document, "el documento")
    _check_keys(top, _TOP_KEYS, "el documento")
    if top["esquema"] != EXPORT_SCHEMA:
        raise _Invalid(f"esquema no reconocido (se espera {EXPORT_SCHEMA})")
    municipality = top["municipio"]
    if not isinstance(municipality, str) or _MUNICIPALITY_RE.fullmatch(municipality) is None:
        raise _Invalid("municipio no es un código INE de 5 dígitos")
    regime = top["regimen"]
    if regime not in get_args(ExportRegime):
        raise _Invalid("regimen no reconocido")
    decisions = top["decisiones"]
    if not isinstance(decisions, list):
        raise _Invalid("decisiones debe ser una lista")
    return RawExport(
        municipio=municipality,
        exportado_en=_instant(top["exportado_en"], "exportado_en"),
        regimen=cast(ExportRegime, regime),
        decisiones=tuple(
            _decision(raw, position) for position, raw in enumerate(decisions, start=1)
        ),
        resumen=_summary(top["resumen"]),
    )


def build_export(raw: RawExport) -> BackofficeExport:
    """Construye la entidad (el dominio valida el conjunto)."""
    summary = raw["resumen"]
    return BackofficeExport(
        municipality_code=raw["municipio"],
        exported_at=raw["exportado_en"],
        regime=raw["regimen"],
        decisions=tuple(
            ExportedDecision(
                candidate_id=d["candidate_id"],
                candidate_sha256=d["candidate_sha256"],
                decision=d["decision"],
                reviewer=d["revisora"],
                decided_at=d["decidido_en"],
                decision_id=d["decision_id"],
                mode=d["modalidad"],
                qualifiers=d["calificativos"],
            )
            for d in raw["decisiones"]
        ),
        summary=ExportSummary(
            candidates_with_decisions=summary["candidatos_con_decisiones"],
            exported_candidates=summary["candidatos_exportados"],
            exported_decisions=summary["decisiones_exportadas"],
            not_exported=summary["no_exportados"],
        ),
    )


class BackofficeExportFiles:
    """Implementa `BackofficeExportSource` sobre ficheros: `read(entry)` lee `Path(entry)`."""

    def read(self, entry: str) -> BackofficeExport:
        path = Path(entry)
        try:
            if not path.is_file():
                raise BackofficeExportFileError(entry, "el fichero no existe")
            if path.stat().st_size > MAX_EXPORT_BYTES:
                raise BackofficeExportFileError(entry, f"pasa de {MAX_EXPORT_BYTES} bytes")
            data = path.read_bytes()
        except OSError as exc:
            raise BackofficeExportFileError(entry, "no se puede leer") from exc
        try:
            return build_export(parse_export(data))
        except _Invalid as exc:
            raise BackofficeExportFileError(entry, str(exc)) from exc
        except InvalidBackofficeExportError as exc:
            raise BackofficeExportFileError(entry, str(exc)) from exc

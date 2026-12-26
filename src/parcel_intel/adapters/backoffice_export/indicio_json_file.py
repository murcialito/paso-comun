"""Lectura estricta de una exportación `exportacion_indicios@1` del backoffice — historia #566,
ADR de #513 §5 y §9 (patrón del ADR 0094).

El fundador descarga `GET /api/indicios/exportar` a `data/raw/backoffice/` (fuera de git) y
`importar-decisiones-indicios` la lee aquí. Formato cerrado:

    {"esquema": "exportacion_indicios@1", "municipio": "28043",
     "exportado_en": "AAAA-MM-DDTHH:MM:SSZ", "regimen": "doble" | "transicion",
     "decisiones": [{"tramo_id", "tramo_sha256", "decision", "revisora", "decidido_en",
                     "decision_id", "modalidad"}],
     "resumen": {"tramos_con_decisiones", "tramos_exportados", "decisiones_exportadas",
                 "no_exportados": {<motivo>: <entero>, ...}}}

Todo se comprueba sobre el fichero entero antes de construir nada; cualquier desviación lo
rechaza entero (también una clave `nota`, que no existe en este formato). Con stdlib `json`, no
pydantic: sus errores repiten la entrada. Los mensajes solo nombran campos y posiciones
(«decisión 3»); las claves desconocidas se cuentan sin nombrarlas. Los ayudantes de lectura son
los de `json_file.py` (candidatos), sin cambios.
"""

import json
from datetime import datetime
from pathlib import Path
from typing import TypedDict, cast, get_args

from parcel_intel.adapters.backoffice_export.json_file import (
    MAX_EXPORT_BYTES,
    _check_keys,
    _count,
    _DuplicateKey,
    _has_at_sign,
    _instant,
    _Invalid,
    _no_duplicates,
    _object,
)
from parcel_intel.domain.backoffice_export import (
    MUNICIPALITY_RE,
    ExportDecisionValue,
    ExportRegime,
    is_decision_id,
)
from parcel_intel.domain.candidate_review import is_sha256
from parcel_intel.domain.human_review import is_github_user
from parcel_intel.domain.indicio_backoffice_export import (
    INDICIO_EXPORT_SCHEMA,
    INDICIO_NOT_EXPORTED_REASONS,
    ExportedIndicioDecision,
    IndicioBackofficeExport,
    IndicioExportSummary,
    InvalidIndicioExportError,
)
from parcel_intel.domain.indicio_review import (
    INDICIO_QUALIFIERS,
    IndicioQualifier,
    IndicioRejectionReason,
    is_tramo_id,
    qualifiers_problem,
    rejection_reason_problem,
)
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.review_resolution import ReviewMode
from parcel_intel.ports.errors import IndicioExportFileError

_TOP_KEYS = frozenset({"esquema", "municipio", "exportado_en", "regimen", "decisiones", "resumen"})
_DECISION_KEYS = frozenset(
    {
        "tramo_id",
        "tramo_sha256",
        "decision",
        "revisora",
        "decidido_en",
        "decision_id",
        "modalidad",
    }
)
_OPTIONAL_DECISION_KEY = "calificativos"  # #760, ADR 0134 §7: solo con `aprobado`
_REASON_DECISION_KEY = "motivo"  # #1047: solo con `rechazado`, de la lista cerrada
_OPTIONAL_DECISION_KEYS = frozenset({_OPTIONAL_DECISION_KEY, _REASON_DECISION_KEY})
_SUMMARY_KEYS = frozenset(
    {"tramos_con_decisiones", "tramos_exportados", "decisiones_exportadas", "no_exportados"}
)
_REASON_KEYS = frozenset(INDICIO_NOT_EXPORTED_REASONS)


class RawIndicioDecision(TypedDict):
    tramo_id: str
    tramo_sha256: str
    decision: ExportDecisionValue
    revisora: str
    decidido_en: datetime
    decision_id: str
    modalidad: ReviewMode
    calificativos: tuple[IndicioQualifier, ...]
    motivo: IndicioRejectionReason | None


class RawIndicioSummary(TypedDict):
    tramos_con_decisiones: int
    tramos_exportados: int
    decisiones_exportadas: int
    no_exportados: tuple[tuple[str, int], ...]


class RawIndicioExport(TypedDict):
    municipio: str
    exportado_en: datetime
    regimen: ExportRegime
    decisiones: tuple[RawIndicioDecision, ...]
    resumen: RawIndicioSummary


def _decision(raw: object, position: int) -> RawIndicioDecision:
    where = f"decisión {position}"
    data = _object(raw, where)
    _check_keys(
        {k: v for k, v in data.items() if k not in _OPTIONAL_DECISION_KEYS},
        _DECISION_KEYS,
        where,
    )
    tramo_id = data["tramo_id"]
    if not is_tramo_id(tramo_id):
        raise _Invalid(f"{where}: tramo_id no cumple el formato de id de tramo")
    sha = data["tramo_sha256"]
    if not is_sha256(sha):
        raise _Invalid(f"{where}: tramo_sha256 no son 64 hex minúsculas")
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
    qualifiers = _qualifiers(data, decision == "aprobado", where)
    reason = _reason(data, decision == "rechazado", where)
    return RawIndicioDecision(
        tramo_id=cast(str, tramo_id),
        tramo_sha256=cast(str, sha),
        decision=cast(ExportDecisionValue, decision),
        revisora=cast(str, reviewer),
        decidido_en=_instant(data["decidido_en"], f"{where}: decidido_en"),
        decision_id=cast(str, decision_id),
        modalidad=cast(ReviewMode, mode),
        calificativos=qualifiers,
        motivo=reason,
    )


def _reason(data: dict[str, object], rejected: bool, where: str) -> IndicioRejectionReason | None:
    """`motivo` opcional (#1047): un texto de la lista cerrada, solo con `rechazado`. Ausente →
    `None`. Motivos fijos, sin valores: lo que no está en la lista no entra nunca."""
    if _REASON_DECISION_KEY not in data:
        return None
    raw = data[_REASON_DECISION_KEY]
    if not isinstance(raw, str):
        raise _Invalid(f"{where}: motivo debe ser un texto")
    problem = rejection_reason_problem(raw, rejected)
    if problem is not None:
        raise _Invalid(f"{where}: {problem}")
    return cast(IndicioRejectionReason, raw)


def _qualifiers(
    data: dict[str, object], approved: bool, where: str
) -> tuple[IndicioQualifier, ...]:
    """`calificativos` opcional: lista no vacía de la lista cerrada, sin repetidos, solo con
    `aprobado`. Ausente → `()`. Motivos fijos, sin valores."""
    if _OPTIONAL_DECISION_KEY not in data:
        return ()
    raw = data[_OPTIONAL_DECISION_KEY]
    if not isinstance(raw, list) or not raw or not all(isinstance(q, str) for q in raw):
        raise _Invalid(f"{where}: calificativos debe ser una lista de textos no vacía")
    ordered = tuple(sorted(raw, key=lambda q: (q not in INDICIO_QUALIFIERS, q)))
    if all(q in INDICIO_QUALIFIERS for q in ordered):
        ordered = tuple(sorted(ordered, key=INDICIO_QUALIFIERS.index))
    problem = qualifiers_problem(ordered, approved)
    if problem is not None:
        raise _Invalid(f"{where}: {problem}")
    return cast(tuple[IndicioQualifier, ...], ordered)


def _summary(raw: object) -> RawIndicioSummary:
    data = _object(raw, "resumen")
    _check_keys(data, _SUMMARY_KEYS, "resumen")
    reasons = _object(data["no_exportados"], "resumen: no_exportados")
    _check_keys(reasons, _REASON_KEYS, "resumen: no_exportados")
    return RawIndicioSummary(
        tramos_con_decisiones=_count(
            data["tramos_con_decisiones"], "resumen: tramos_con_decisiones"
        ),
        tramos_exportados=_count(data["tramos_exportados"], "resumen: tramos_exportados"),
        decisiones_exportadas=_count(
            data["decisiones_exportadas"], "resumen: decisiones_exportadas"
        ),
        no_exportados=tuple(
            (reason, _count(reasons[reason], f"resumen: no_exportados.{reason}"))
            for reason in INDICIO_NOT_EXPORTED_REASONS
        ),
    )


def parse_indicio_export(data: bytes) -> RawIndicioExport:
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
    if top["esquema"] != INDICIO_EXPORT_SCHEMA:
        raise _Invalid(f"esquema no reconocido (se espera {INDICIO_EXPORT_SCHEMA})")
    municipality = top["municipio"]
    if not isinstance(municipality, str) or MUNICIPALITY_RE.fullmatch(municipality) is None:
        raise _Invalid("municipio no es un código INE de 5 dígitos")
    regime = top["regimen"]
    if regime not in get_args(ExportRegime):
        raise _Invalid("regimen no reconocido")
    decisions = top["decisiones"]
    if not isinstance(decisions, list):
        raise _Invalid("decisiones debe ser una lista")
    return RawIndicioExport(
        municipio=municipality,
        exportado_en=_instant(top["exportado_en"], "exportado_en"),
        regimen=cast(ExportRegime, regime),
        decisiones=tuple(
            _decision(raw, position) for position, raw in enumerate(decisions, start=1)
        ),
        resumen=_summary(top["resumen"]),
    )


def build_indicio_export(raw: RawIndicioExport) -> IndicioBackofficeExport:
    """Construye la entidad (el dominio valida el conjunto)."""
    summary = raw["resumen"]
    return IndicioBackofficeExport(
        municipality_code=raw["municipio"],
        exported_at=raw["exportado_en"],
        regime=raw["regimen"],
        decisions=tuple(
            ExportedIndicioDecision(
                tramo_id=d["tramo_id"],
                tramo_sha256=d["tramo_sha256"],
                decision=d["decision"],
                reviewer=d["revisora"],
                decided_at=d["decidido_en"],
                decision_id=d["decision_id"],
                mode=d["modalidad"],
                qualifiers=d["calificativos"],
                rejection_reason=d["motivo"],
            )
            for d in raw["decisiones"]
        ),
        summary=IndicioExportSummary(
            tramos_with_decisions=summary["tramos_con_decisiones"],
            exported_tramos=summary["tramos_exportados"],
            exported_decisions=summary["decisiones_exportadas"],
            not_exported=summary["no_exportados"],
        ),
    )


class IndicioExportFiles:
    """Implementa `IndicioExportSource` sobre ficheros: `read(entry)` lee `Path(entry)`."""

    def read(self, entry: str) -> IndicioBackofficeExport:
        path = Path(entry)
        try:
            if not path.is_file():
                raise IndicioExportFileError(entry, "el fichero no existe")
            if path.stat().st_size > MAX_EXPORT_BYTES:
                raise IndicioExportFileError(entry, f"pasa de {MAX_EXPORT_BYTES} bytes")
            data = path.read_bytes()
        except OSError as exc:
            raise IndicioExportFileError(entry, "no se puede leer") from exc
        try:
            return build_indicio_export(parse_indicio_export(data))
        except _Invalid as exc:
            raise IndicioExportFileError(entry, str(exc)) from exc
        except InvalidIndicioExportError as exc:
            raise IndicioExportFileError(entry, str(exc)) from exc

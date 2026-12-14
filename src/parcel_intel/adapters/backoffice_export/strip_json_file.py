"""Lectura estricta de una exportación `exportacion_franjas@1` del backoffice — historia #775,
ADR de #769 (patrón de `indicio_json_file.py`, #566).

El fundador descarga `GET /api/franjas/exportar` a `data/raw/backoffice/` (fuera de git) y
`importar-decisiones-franja` la lee aquí. Formato cerrado:

    {"esquema": "exportacion_franjas@1", "municipio": "28043",
     "exportado_en": "AAAA-MM-DDTHH:MM:SSZ", "regimen": "doble" | "transicion",
     "decisiones": [{"franja_id", "franja_sha256", "decision", "revisora", "decidido_en",
                     "decision_id", "modalidad"}],
     "resumen": {"franjas_con_decisiones", "franjas_exportadas", "decisiones_exportadas",
                 "no_exportados": {<motivo>: <entero>, ...}}}

Todo se comprueba sobre el fichero entero antes de construir nada; cualquier desviación lo
rechaza entero (también una clave `nota`, que no existe en este formato). Con stdlib `json`, no
pydantic: sus errores repiten la entrada. Los mensajes solo nombran campos y posiciones.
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
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.review_resolution import ReviewMode
from parcel_intel.domain.strip_review_import import (
    STRIP_EXPORT_SCHEMA,
    STRIP_NOT_EXPORTED_REASONS,
    ExportedStripDecision,
    InvalidStripExportError,
    StripBackofficeExport,
    StripExportSummary,
    is_strip_item_id,
)
from parcel_intel.ports.errors import StripExportFileError

_TOP_KEYS = frozenset({"esquema", "municipio", "exportado_en", "regimen", "decisiones", "resumen"})
_DECISION_KEYS = frozenset(
    {
        "franja_id",
        "franja_sha256",
        "decision",
        "revisora",
        "decidido_en",
        "decision_id",
        "modalidad",
    }
)
_SUMMARY_KEYS = frozenset(
    {"franjas_con_decisiones", "franjas_exportadas", "decisiones_exportadas", "no_exportados"}
)
_REASON_KEYS = frozenset(STRIP_NOT_EXPORTED_REASONS)


class RawStripDecision(TypedDict):
    franja_id: str
    franja_sha256: str
    decision: ExportDecisionValue
    revisora: str
    decidido_en: datetime
    decision_id: str
    modalidad: ReviewMode


class RawStripSummary(TypedDict):
    franjas_con_decisiones: int
    franjas_exportadas: int
    decisiones_exportadas: int
    no_exportados: tuple[tuple[str, int], ...]


class RawStripExport(TypedDict):
    municipio: str
    exportado_en: datetime
    regimen: ExportRegime
    decisiones: tuple[RawStripDecision, ...]
    resumen: RawStripSummary


def _decision(raw: object, position: int) -> RawStripDecision:
    where = f"decisión {position}"
    data = _object(raw, where)
    _check_keys(data, _DECISION_KEYS, where)
    strip_id = data["franja_id"]
    if not is_strip_item_id(strip_id):
        raise _Invalid(f"{where}: franja_id no cumple el formato de id de franja")
    sha = data["franja_sha256"]
    if not is_sha256(sha):
        raise _Invalid(f"{where}: franja_sha256 no son 64 hex minúsculas")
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
    return RawStripDecision(
        franja_id=cast(str, strip_id),
        franja_sha256=cast(str, sha),
        decision=cast(ExportDecisionValue, decision),
        revisora=cast(str, reviewer),
        decidido_en=_instant(data["decidido_en"], f"{where}: decidido_en"),
        decision_id=cast(str, decision_id),
        modalidad=cast(ReviewMode, mode),
    )


def _summary(raw: object) -> RawStripSummary:
    data = _object(raw, "resumen")
    _check_keys(data, _SUMMARY_KEYS, "resumen")
    reasons = _object(data["no_exportados"], "resumen: no_exportados")
    _check_keys(reasons, _REASON_KEYS, "resumen: no_exportados")
    return RawStripSummary(
        franjas_con_decisiones=_count(
            data["franjas_con_decisiones"], "resumen: franjas_con_decisiones"
        ),
        franjas_exportadas=_count(data["franjas_exportadas"], "resumen: franjas_exportadas"),
        decisiones_exportadas=_count(
            data["decisiones_exportadas"], "resumen: decisiones_exportadas"
        ),
        no_exportados=tuple(
            (reason, _count(reasons[reason], f"resumen: no_exportados.{reason}"))
            for reason in STRIP_NOT_EXPORTED_REASONS
        ),
    )


def parse_strip_export(data: bytes) -> RawStripExport:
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
    if top["esquema"] != STRIP_EXPORT_SCHEMA:
        raise _Invalid(f"esquema no reconocido (se espera {STRIP_EXPORT_SCHEMA})")
    municipality = top["municipio"]
    if not isinstance(municipality, str) or MUNICIPALITY_RE.fullmatch(municipality) is None:
        raise _Invalid("municipio no es un código INE de 5 dígitos")
    regime = top["regimen"]
    if regime not in get_args(ExportRegime):
        raise _Invalid("regimen no reconocido")
    decisions = top["decisiones"]
    if not isinstance(decisions, list):
        raise _Invalid("decisiones debe ser una lista")
    return RawStripExport(
        municipio=municipality,
        exportado_en=_instant(top["exportado_en"], "exportado_en"),
        regimen=cast(ExportRegime, regime),
        decisiones=tuple(
            _decision(raw, position) for position, raw in enumerate(decisions, start=1)
        ),
        resumen=_summary(top["resumen"]),
    )


def build_strip_export(raw: RawStripExport) -> StripBackofficeExport:
    """Construye la entidad (el dominio valida el conjunto)."""
    summary = raw["resumen"]
    return StripBackofficeExport(
        municipality_code=raw["municipio"],
        exported_at=raw["exportado_en"],
        regime=raw["regimen"],
        decisions=tuple(
            ExportedStripDecision(
                franja_id=d["franja_id"],
                franja_sha256=d["franja_sha256"],
                decision=d["decision"],
                reviewer=d["revisora"],
                decided_at=d["decidido_en"],
                decision_id=d["decision_id"],
                mode=d["modalidad"],
            )
            for d in raw["decisiones"]
        ),
        summary=StripExportSummary(
            strips_with_decisions=summary["franjas_con_decisiones"],
            exported_strips=summary["franjas_exportadas"],
            exported_decisions=summary["decisiones_exportadas"],
            not_exported=summary["no_exportados"],
        ),
    )


class StripExportFiles:
    """Implementa `StripExportSource` sobre ficheros: `read(entry)` lee `Path(entry)`."""

    def read(self, entry: str) -> StripBackofficeExport:
        path = Path(entry)
        try:
            if not path.is_file():
                raise StripExportFileError(entry, "el fichero no existe")
            if path.stat().st_size > MAX_EXPORT_BYTES:
                raise StripExportFileError(entry, f"pasa de {MAX_EXPORT_BYTES} bytes")
            data = path.read_bytes()
        except OSError as exc:
            raise StripExportFileError(entry, "no se puede leer") from exc
        try:
            return build_strip_export(parse_strip_export(data))
        except _Invalid as exc:
            raise StripExportFileError(entry, str(exc)) from exc
        except InvalidStripExportError as exc:
            raise StripExportFileError(entry, str(exc)) from exc

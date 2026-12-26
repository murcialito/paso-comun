"""Lectura estricta de una exportación `exportacion_campo@1` del backoffice — historia #658,
ADR 0123 §4 y §6 (patrón del ADR 0094).

El fundador descarga `GET /api/campo/exportar` a `data/raw/backoffice/` (fuera de git) e
`importar-campo` la lee aquí. Formato cerrado:

    {"esquema": "exportacion_campo@1", "municipio": "28043", "exportado_en": "AAAA-MM-DDTHH:MM:SSZ",
     "registros": [{"coleccion", "id", "indicio"?, "huella", "resultado", "mes", "revisora",
                    "registrado_en", "registro_id"}],
     "resumen": {"registros_leidos", "registros_exportados",
                 "no_exportados": {<motivo>: <entero>, ...}, "con_fotos"}}

Todo se comprueba sobre el fichero entero antes de construir nada; cualquier desviación lo
rechaza entero (también las claves `nota`, `fotos` o `comprobado_en`, que no existen en este
formato). La barrera de formas (referencia catastral, localizador, DNI/NIE/NIF, correo,
sociedad) se pasa a toda cadena **antes** de la forma de cada campo (lección de #623). Con
stdlib `json`, no pydantic: sus errores repiten la entrada. Los mensajes solo nombran campos y
posiciones («registro 3»); las claves desconocidas se cuentan sin nombrarlas. Los ayudantes de
lectura son los de `json_file.py` (candidatos), sin cambios.
"""

import json
from datetime import datetime
from pathlib import Path
from typing import TypedDict, cast

from parcel_intel.adapters.backoffice_export.json_file import (
    MAX_EXPORT_BYTES,
    _count,
    _DuplicateKey,
    _has_at_sign,
    _instant,
    _Invalid,
    _no_duplicates,
    _object,
)
from parcel_intel.domain.archive_citation import archive_text_problem
from parcel_intel.domain.backoffice_export import MUNICIPALITY_RE
from parcel_intel.domain.candidate_review import is_sha256
from parcel_intel.domain.field_check import (
    FIELD_COLLECTIONS,
    FIELD_RESULTS,
    MONTH_RE,
    RECORD_ID_RE,
    is_field_id,
)
from parcel_intel.domain.field_check_import import (
    FIELD_EXPORT_SCHEMA,
    FIELD_NOT_EXPORTED_REASONS,
    ExportedFieldRecord,
    FieldCheckExport,
    FieldExportSummary,
    InvalidFieldExportError,
)
from parcel_intel.domain.human_review import is_github_user
from parcel_intel.domain.indicio_review import is_tramo_id
from parcel_intel.ports.errors import FieldCheckExportFileError

_TOP_KEYS = frozenset({"esquema", "municipio", "exportado_en", "registros", "resumen"})
_RECORD_REQUIRED = frozenset(
    {
        "coleccion",
        "id",
        "huella",
        "resultado",
        "mes",
        "revisora",
        "registrado_en",
        "registro_id",
    }
)
_RECORD_ALLOWED = _RECORD_REQUIRED | {"indicio"}
_SUMMARY_KEYS = frozenset(
    {"registros_leidos", "registros_exportados", "no_exportados", "con_fotos"}
)
_REASON_KEYS = frozenset(FIELD_NOT_EXPORTED_REASONS)


class RawFieldRecord(TypedDict):
    coleccion: str
    id: str
    indicio: str | None
    huella: str
    resultado: str
    mes: str
    revisora: str
    registrado_en: datetime
    registro_id: str


class RawFieldSummary(TypedDict):
    registros_leidos: int
    registros_exportados: int
    no_exportados: tuple[tuple[str, int], ...]
    con_fotos: int


class RawFieldExport(TypedDict):
    municipio: str
    exportado_en: datetime
    registros: tuple[RawFieldRecord, ...]
    resumen: RawFieldSummary


def _keys(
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


def _barrier(value: object, *, top: bool = False) -> None:
    """Barrera de formas sobre toda cadena (valores y claves), salvo el valor de `esquema`."""
    if isinstance(value, str):
        problem = archive_text_problem(value)
        if problem is not None:
            raise _Invalid(f"una cadena {problem}")
    elif isinstance(value, dict):
        for key, item in value.items():
            _barrier(key)
            if top and key == "esquema" and isinstance(item, str):
                continue
            _barrier(item)
    elif isinstance(value, list):
        for item in value:
            _barrier(item)


def _record(raw: object, position: int, admit_roots: bool = False) -> RawFieldRecord:
    where = f"registro {position}"
    data = _object(raw, where)
    _keys(data, _RECORD_REQUIRED, _RECORD_ALLOWED, where)
    collection = data["coleccion"]
    if not isinstance(collection, str) or collection not in FIELD_COLLECTIONS:
        raise _Invalid(f"{where}: coleccion no reconocida")
    element_id = data["id"]
    if not is_field_id(collection, element_id):
        raise _Invalid(f"{where}: id no cumple el formato de su colección")
    indicio = data.get("indicio")
    if collection == "indicios":
        if indicio is None and admit_roots:
            pass  # raíz de una copia de tanda (#1081, ADR 0179 §4)
        elif not is_tramo_id(indicio):
            raise _Invalid(f"{where}: indicio ausente o sin la forma de id")
    elif "indicio" in data:
        raise _Invalid(f"{where}: indicio solo se admite en indicios")
    sha = data["huella"]
    if not is_sha256(sha):
        raise _Invalid(f"{where}: huella no son 64 hex minúsculas")
    result = data["resultado"]
    if not isinstance(result, str) or result not in FIELD_RESULTS:
        raise _Invalid(f"{where}: resultado no reconocido")
    month = data["mes"]
    if not isinstance(month, str) or MONTH_RE.fullmatch(month) is None:
        raise _Invalid(f"{where}: mes no tiene la forma AAAA-MM")
    reviewer = data["revisora"]
    if not is_github_user(reviewer):
        raise _Invalid(f"{where}: revisora no es un usuario de GitHub válido ni pc-<n>")
    record_id = data["registro_id"]
    if not isinstance(record_id, str) or RECORD_ID_RE.fullmatch(record_id) is None:
        raise _Invalid(f"{where}: registro_id no cumple ^[0-9a-f]{{16}}$")
    return RawFieldRecord(
        coleccion=collection,
        id=cast(str, element_id),
        indicio=cast("str | None", indicio),
        huella=cast(str, sha),
        resultado=result,
        mes=month,
        revisora=cast(str, reviewer),
        registrado_en=_instant(data["registrado_en"], f"{where}: registrado_en"),
        registro_id=record_id,
    )


def _summary(raw: object) -> RawFieldSummary:
    data = _object(raw, "resumen")
    _keys(data, _SUMMARY_KEYS, _SUMMARY_KEYS, "resumen")
    reasons = _object(data["no_exportados"], "resumen: no_exportados")
    _keys(reasons, _REASON_KEYS, _REASON_KEYS, "resumen: no_exportados")
    return RawFieldSummary(
        registros_leidos=_count(data["registros_leidos"], "resumen: registros_leidos"),
        registros_exportados=_count(data["registros_exportados"], "resumen: registros_exportados"),
        no_exportados=tuple(
            (reason, _count(reasons[reason], f"resumen: no_exportados.{reason}"))
            for reason in FIELD_NOT_EXPORTED_REASONS
        ),
        con_fotos=_count(data["con_fotos"], "resumen: con_fotos"),
    )


def parse_field_export(data: bytes, admit_roots: bool = False) -> RawFieldExport:
    """Valida los bytes de una exportación entera y devuelve sus campos tipados; lanza
    `_Invalid` con el motivo (sin valores)."""
    if len(data) > MAX_EXPORT_BYTES:
        raise _Invalid(f"pasa de {MAX_EXPORT_BYTES} bytes")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _Invalid("no es UTF-8") from exc
    try:
        document = json.loads(text, object_pairs_hook=_no_duplicates)
    except _DuplicateKey as exc:
        raise _Invalid("una clave JSON está repetida") from exc
    except json.JSONDecodeError as exc:
        raise _Invalid(f"no es JSON válido (línea {exc.lineno}, columna {exc.colno})") from exc
    except RecursionError as exc:
        raise _Invalid("el documento está anidado demasiado hondo") from exc
    if _has_at_sign(document, top=True):
        raise _Invalid("contiene una @ (los correos no pueden llegar a curated/)")
    _barrier(document, top=True)
    top = _object(document, "el documento")
    _keys(top, _TOP_KEYS, _TOP_KEYS, "el documento")
    if top["esquema"] != FIELD_EXPORT_SCHEMA:
        raise _Invalid(f"esquema no reconocido (se espera {FIELD_EXPORT_SCHEMA})")
    municipality = top["municipio"]
    if not isinstance(municipality, str) or MUNICIPALITY_RE.fullmatch(municipality) is None:
        raise _Invalid("municipio no es un código INE de 5 dígitos")
    records = top["registros"]
    if not isinstance(records, list):
        raise _Invalid("registros debe ser una lista")
    return RawFieldExport(
        municipio=municipality,
        exportado_en=_instant(top["exportado_en"], "exportado_en"),
        registros=tuple(
            _record(raw, position, admit_roots) for position, raw in enumerate(records, start=1)
        ),
        resumen=_summary(top["resumen"]),
    )


def build_field_export(raw: RawFieldExport) -> FieldCheckExport:
    """Construye la entidad (el dominio valida el conjunto)."""
    summary = raw["resumen"]
    return FieldCheckExport(
        municipality_code=raw["municipio"],
        exported_at=raw["exportado_en"],
        records=tuple(
            ExportedFieldRecord(
                collection=r["coleccion"],
                element_id=r["id"],
                fingerprint=r["huella"],
                result=r["resultado"],
                month=r["mes"],
                reviewer=r["revisora"],
                registered_at=r["registrado_en"],
                record_id=r["registro_id"],
                indicio=r["indicio"],
            )
            for r in raw["registros"]
        ),
        summary=FieldExportSummary(
            records_read=summary["registros_leidos"],
            records_exported=summary["registros_exportados"],
            not_exported=summary["no_exportados"],
            with_photos=summary["con_fotos"],
        ),
    )


class FieldCheckExportFiles:
    """Implementa `FieldCheckExportSource` sobre ficheros: `read(entry)` lee `Path(entry)`.
    `admit_roots` (#1081, ADR 0179 §4) admite registros de `indicios` sin `indicio`: las raíces
    de la exportación con `raices_tanda=1`."""

    def __init__(self, admit_roots: bool = False) -> None:
        self._admit_roots = admit_roots

    def read(self, entry: str) -> FieldCheckExport:
        path = Path(entry)
        try:
            if not path.is_file():
                raise FieldCheckExportFileError(entry, "el fichero no existe")
            if path.stat().st_size > MAX_EXPORT_BYTES:
                raise FieldCheckExportFileError(entry, f"pasa de {MAX_EXPORT_BYTES} bytes")
            data = path.read_bytes()
        except OSError as exc:
            raise FieldCheckExportFileError(entry, "no se puede leer") from exc
        try:
            return build_field_export(parse_field_export(data, self._admit_roots))
        except _Invalid as exc:
            raise FieldCheckExportFileError(entry, str(exc)) from exc
        except InvalidFieldExportError as exc:
            raise FieldCheckExportFileError(entry, str(exc)) from exc

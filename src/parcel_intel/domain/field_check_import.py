"""Exportación de comprobaciones de campo del backoffice e importación a `curated/campo/` —
historia #658, ADR 0123 (§4 y §6), que aplica el patrón de #418 y #566.

Consume `exportacion_campo@1` (el fichero que da `GET /api/campo/exportar`, #656). Cada registro
exportado se convierte en una `FieldCheck` de `campo/<ine>/<alias>.json` (formato `campo@1` de
#655) y se fusiona con lo que ya hay por `registrado_en`. El fichero nunca trae nota, fotos ni
`comprobado_en`: a `curated/` (público) solo llega resultado, mes, huella, alias, instante de
registro y `registro_id`.

Los mensajes de error nombran campos, posiciones e ids ya validados; nunca un valor rechazado.
Lo común con las decisiones vive en `review_import.py`. Solo stdlib.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from parcel_intel.domain.candidate_review import is_sha256
from parcel_intel.domain.field_check import (
    FIELD_COLLECTIONS,
    FIELD_RESULTS,
    MONTH_RE,
    RECORD_ID_RE,
    FieldCheck,
    FieldCollection,
    FieldResult,
    InvalidFieldCheckError,
    is_field_id,
)
from parcel_intel.domain.human_review import github_user_key, is_github_user
from parcel_intel.domain.indicio_review import is_tramo_id
from parcel_intel.domain.review_import import (
    ImportOutcome,
    InvalidReviewImportError,
    is_count,
    is_utc_second,
    merge_by_instant,
)

FIELD_EXPORT_SCHEMA: Final = "exportacion_campo@1"
FIELD_NOT_EXPORTED_REASONS: Final[tuple[str, ...]] = ("huella_caducada", "fuera_del_indice")
"""El mismo orden y conjunto que `no` de `exportarCampo` en `infra/revision-worker/src/api.js`
(un test lo compara)."""
FIELD_REEXPORT_HINT: Final = "vuelve a armar el backoffice, registrar y exportar"
_MUNICIPALITY_RE: Final = re.compile(r"[0-9]{5}")


class InvalidFieldExportError(ValueError):
    """La exportación de campo no cumple sus invariantes. El mensaje nombra campos, posiciones y
    ids ya validados; nunca el valor rechazado."""


@dataclass(frozen=True)
class ExportedFieldRecord:
    """Un registro de `exportacion_campo@1`: `{coleccion, id, indicio?, huella, resultado, mes,
    revisora, registrado_en, registro_id}`."""

    collection: str
    element_id: str
    fingerprint: str  # 64 hex
    result: str
    month: str  # AAAA-MM
    reviewer: str  # alias: usuario de GitHub o `pc-<n>`
    registered_at: datetime  # UTC, sin microsegundos
    record_id: str  # 16 hex
    indicio: str | None = None  # solo (y siempre) en `indicios`

    def __post_init__(self) -> None:
        if self.collection not in FIELD_COLLECTIONS:
            raise InvalidFieldExportError("registro: coleccion no reconocida")
        if not is_field_id(self.collection, self.element_id):
            raise InvalidFieldExportError("registro: id no cumple el formato de su colección")
        where = self.element_id
        if not is_sha256(self.fingerprint):
            raise InvalidFieldExportError(f"{where}: huella no son 64 hex minúsculas")
        if self.result not in FIELD_RESULTS:
            raise InvalidFieldExportError(f"{where}: resultado no reconocido")
        if not isinstance(self.month, str) or MONTH_RE.fullmatch(self.month) is None:
            raise InvalidFieldExportError(f"{where}: mes debe tener la forma AAAA-MM")
        if not is_github_user(self.reviewer):
            raise InvalidFieldExportError(f"{where}: revisora no es un alias válido")
        if not is_utc_second(self.registered_at):
            raise InvalidFieldExportError(f"{where}: registrado_en debe ser un instante UTC")
        if RECORD_ID_RE.fullmatch(self.record_id) is None:
            raise InvalidFieldExportError(f"{where}: registro_id no cumple ^[0-9a-f]{{16}}$")
        if self.collection == "indicios":
            # Sin `indicio` solo en la raíz de una copia de tanda (#1081, ADR 0179 §4): el origen ya
            # no está en el índice, y el lector normal sigue exigiéndolo.
            if self.indicio is not None and not is_tramo_id(self.indicio):
                raise InvalidFieldExportError(f"{where}: indicio sin la forma de id")
        elif self.indicio is not None:
            raise InvalidFieldExportError(f"{where}: indicio solo se admite en indicios")

    @property
    def key(self) -> tuple[str, str]:
        return (self.collection, self.element_id)


@dataclass(frozen=True)
class FieldExportSummary:
    """`resumen`; `not_exported` va en el orden de `FIELD_NOT_EXPORTED_REASONS`."""

    records_read: int
    records_exported: int
    not_exported: tuple[tuple[str, int], ...]
    with_photos: int

    def __post_init__(self) -> None:
        for name, value in (
            ("registros_leidos", self.records_read),
            ("registros_exportados", self.records_exported),
            ("con_fotos", self.with_photos),
        ):
            if not is_count(value):
                raise InvalidFieldExportError(f"resumen: {name} debe ser un entero >= 0")
        if tuple(reason for reason, _ in self.not_exported) != FIELD_NOT_EXPORTED_REASONS:
            raise InvalidFieldExportError("resumen: no_exportados no tiene los motivos esperados")
        for reason, count in self.not_exported:
            if not is_count(count):
                raise InvalidFieldExportError(
                    f"resumen: no_exportados.{reason} debe ser un entero >= 0"
                )


@dataclass(frozen=True)
class FieldCheckExport:
    """Una `exportacion_campo@1` entera, ya validada como conjunto."""

    municipality_code: str
    exported_at: datetime  # UTC
    records: tuple[ExportedFieldRecord, ...]
    summary: FieldExportSummary

    def __post_init__(self) -> None:
        if not isinstance(self.municipality_code, str) or not _MUNICIPALITY_RE.fullmatch(
            self.municipality_code
        ):
            raise InvalidFieldExportError("municipio no es un código INE de 5 dígitos")
        if not is_utc_second(self.exported_at):
            raise InvalidFieldExportError("exportado_en debe ser un instante UTC")
        seen: set[tuple[str, str, str]] = set()
        for record in self.records:
            key = (github_user_key(record.reviewer), *record.key)
            if key in seen:
                raise InvalidFieldExportError(
                    f"{record.element_id}: registro repetido de la misma revisora"
                )
            seen.add(key)
            if record.registered_at > self.exported_at:
                raise InvalidFieldExportError(
                    f"{record.element_id}: registrado_en posterior a exportado_en"
                )
        summary = self.summary
        if summary.records_exported != len(self.records):
            raise InvalidFieldExportError("resumen: registros_exportados no cuadra con registros")
        not_exported = sum(count for _, count in summary.not_exported)
        if summary.records_read < summary.records_exported + not_exported:
            raise InvalidFieldExportError(
                "resumen: registros_leidos no cuadra con los exportados y no exportados"
            )
        if summary.with_photos > summary.records_read:
            raise InvalidFieldExportError("resumen: con_fotos pasa de registros_leidos")


def _collection(value: str) -> FieldCollection:
    return "indicios" if value == "indicios" else "candidatos"


def _result(value: str) -> FieldResult:
    return "comprobado_en_campo" if value == "comprobado_en_campo" else "no_comprobable"


def to_field_check(record: ExportedFieldRecord, indicio: str | None) -> FieldCheck:
    """El registro como entrada de `campo/<alias>.json`. `indicio` es el id público de la
    feature publicada de hoy (solo para `indicios`); el del fichero exportado no se usa."""
    try:
        return FieldCheck(
            collection=_collection(record.collection),
            element_id=record.element_id,
            result=_result(record.result),
            month=record.month,
            fingerprint=record.fingerprint,
            checked_by=record.reviewer,
            registered_at=record.registered_at,
            record_id=record.record_id,
            indicio=indicio if record.collection == "indicios" else None,
        )
    except InvalidFieldCheckError as error:
        raise InvalidFieldExportError(str(error)) from error


@dataclass(frozen=True)
class FieldCheckReviewerFile:
    """Contenido de `campo/<ine>/<reviewer>.json`: comprobaciones de esa persona."""

    reviewer: str  # nombre exacto del fichero, sin `.json`
    checks: tuple[FieldCheck, ...]

    def __post_init__(self) -> None:
        if not is_github_user(self.reviewer):
            raise InvalidFieldExportError("campo/: nombre de fichero no válido")
        keys = [c.key for c in self.checks]
        if keys != sorted(set(keys)):
            raise InvalidFieldExportError(
                "campo/: las comprobaciones van por elemento, sin repetir"
            )
        for check in self.checks:
            if check.checked_by != self.reviewer:
                raise InvalidFieldExportError(
                    f"{check.element_id}: comprobación de otra persona en el fichero"
                )


@dataclass(frozen=True)
class MergedFieldCheckFile:
    file: FieldCheckReviewerFile
    outcomes: tuple[tuple[str, ImportOutcome], ...]  # ("<coleccion>/<id>", resultado)
    changed: bool  # alguna nueva o actualizada


def _name(check: FieldCheck) -> str:
    return f"{check.collection}/{check.element_id}"


def _same(a: FieldCheck, b: FieldCheck) -> bool:
    return (
        a.result == b.result
        and a.month == b.month
        and a.fingerprint == b.fingerprint
        and a.registered_at == b.registered_at
        and a.record_id == b.record_id
        and a.indicio == b.indicio
    )


def merge_field_check_file(
    reviewer: str, existing: Sequence[FieldCheck], imported: Sequence[FieldCheck]
) -> MergedFieldCheckFile:
    """Fusiona lo importado para `reviewer` con su fichero (CA4 de #658): sin entrada → `nueva`;
    igual → `sin_cambios`; distinta y anterior → `actualizada`; distinta y posterior →
    `conservada`; distinta con el mismo instante → `InvalidFieldExportError`. Las entradas de
    otros elementos pasan tal cual."""
    try:
        merged, outcomes = merge_by_instant(
            existing,
            imported,
            key=_name,
            instant=lambda c: c.registered_at,
            same=_same,
        )
    except InvalidReviewImportError as error:
        raise InvalidFieldExportError(str(error).replace("revisiones/", "campo/")) from error
    file = FieldCheckReviewerFile(reviewer, tuple(sorted(merged, key=lambda c: c.key)))
    changed = any(outcome in ("nueva", "actualizada") for _, outcome in outcomes)
    return MergedFieldCheckFile(file, outcomes, changed)

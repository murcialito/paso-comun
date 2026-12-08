"""Importar las comprobaciones de campo exportadas del backoffice a
`curated/campo/<ine>/<alias>.json` — historia #658, ADR 0123 §6 (patrón de #418 y #566).

Por municipio, todo o nada: se valida la exportación, la huella actual de cada elemento
(`indicio_fingerprint` sobre el fichero publicado de hoy y la huella de cada candidato que da
la fuente de huellas), lo que ya hay en `curated/campo/` (con el mismo lector que
`revision-campo`), los alias que solo se distinguen por las mayúsculas y el conjunto final con
`reconcile_field_checks`; solo entonces se escribe. Nunca toca `curated/candidatos/` ni
`curated/indicios/`. Sin red, sin reloj, sin LLM. Ningún mensaje repite un valor del fichero:
solo campos, posiciones, ids y valores cerrados.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from parcel_intel.application.import_backoffice_decisions import (
    FailedEntry,
    FailedMunicipality,
    ImportCounts,
)
from parcel_intel.domain.field_check import (
    FieldCheck,
    FieldCheckSet,
    InvalidFieldCheckError,
    reconcile_field_checks,
)
from parcel_intel.domain.field_check_import import (
    FIELD_REEXPORT_HINT,
    ExportedFieldRecord,
    FieldCheckExport,
    InvalidFieldExportError,
    MergedFieldCheckFile,
    merge_field_check_file,
    to_field_check,
)
from parcel_intel.domain.human_review import github_user_key
from parcel_intel.domain.indicio_package import (
    InvalidIndicioError,
    ReviewableIndicio,
    indicio_fingerprint,
    reviewable_indicios,
)
from parcel_intel.domain.published_stretches import PUBLISHED_FORMAT
from parcel_intel.domain.review_import import ImportOutcome, StalePolicy, split_by_fingerprint
from parcel_intel.ports.candidate_fingerprint_source import CandidateFingerprintSource
from parcel_intel.ports.errors import (
    CandidateFingerprintFileError,
    FieldCheckExportFileError,
    FieldCheckFileError,
    FieldCheckSinkError,
    PublishedIndicioFileError,
)
from parcel_intel.ports.field_check_export_source import FieldCheckExportSource
from parcel_intel.ports.field_check_sink import FieldCheckSink
from parcel_intel.ports.field_check_source import FieldCheckSource
from parcel_intel.ports.published_indicio_source import PublishedIndicioSource

REPUBLISH_HINT = "vuelve a publicar con publicar-discrepancias"

__all__ = [
    "FailedEntry",
    "FailedMunicipality",
    "FieldImportResult",
    "FieldMunicipalImport",
    "ImportCounts",
    "ImportFieldChecksUseCase",
]


@dataclass(frozen=True)
class FieldMunicipalImport:
    municipality_code: str
    records: int  # len(export.records)
    files_written: int  # ficheros con alguna nueva o actualizada
    counts: ImportCounts
    warnings: tuple[str, ...]  # sin valores libres
    with_photos: int  # `resumen.con_fotos`: solo un recuento, nunca las fotos
    stale: tuple[str, ...] = ()  # `candidatos/<id>` o `indicios/<id>` saltados por huella
    missing: tuple[str, ...] = ()  # ídem, de elementos que ya no están


@dataclass(frozen=True)
class FieldImportResult:
    imported: tuple[FieldMunicipalImport, ...]
    failed_entries: tuple[FailedEntry, ...]
    failed_municipalities: tuple[FailedMunicipality, ...]

    def ok(self) -> bool:
        return not self.failed_entries and not self.failed_municipalities


class _Failure(Exception):
    """Motivo de fallo de un municipio, ya sin valores."""


def _count(merged: Sequence[MergedFieldCheckFile]) -> ImportCounts:
    outcomes: list[ImportOutcome] = [o for m in merged for _, o in m.outcomes]
    return ImportCounts(
        new=outcomes.count("nueva"),
        updated=outcomes.count("actualizada"),
        unchanged=outcomes.count("sin_cambios"),
        kept=outcomes.count("conservada"),
    )


class ImportFieldChecksUseCase:
    def __init__(
        self,
        exports: FieldCheckExportSource,
        published: PublishedIndicioSource,
        candidates: CandidateFingerprintSource,
        checks: FieldCheckSource,
        sink: FieldCheckSink,
    ) -> None:
        self._exports = exports
        self._published = published
        self._candidates = candidates
        self._checks = checks
        self._sink = sink

    def execute(
        self,
        municipality_codes: Sequence[str],
        entries: Sequence[str],
        stale_policy: StalePolicy = "fallar",
    ) -> FieldImportResult:
        codes = tuple(dict.fromkeys(municipality_codes))
        failed_entries: list[FailedEntry] = []
        by_code: dict[str, list[FieldCheckExport]] = {}
        for position, entry in enumerate(entries, start=1):
            try:
                export = self._exports.read(entry)
            except FieldCheckExportFileError as error:
                failed_entries.append(FailedEntry(position, error.detail))
                continue
            except InvalidFieldExportError as error:
                failed_entries.append(FailedEntry(position, str(error)))
                continue
            if export.municipality_code not in codes:
                failed_entries.append(
                    FailedEntry(position, "municipio no coincide con --municipio")
                )
                continue
            by_code.setdefault(export.municipality_code, []).append(export)
        imported: list[FieldMunicipalImport] = []
        failed: list[FailedMunicipality] = []
        for code in codes:
            found = by_code.get(code, [])
            if not found:
                failed.append(FailedMunicipality(code, "sin exportación válida"))
                continue
            if len(found) > 1:
                failed.append(FailedMunicipality(code, "más de una exportación del municipio"))
                continue
            try:
                imported.append(self._import(found[0], stale_policy))
            except _Failure as error:
                failed.append(FailedMunicipality(code, str(error)))
        return FieldImportResult(tuple(imported), tuple(failed_entries), tuple(failed))

    def _published_items(self, code: str) -> tuple[ReviewableIndicio, ...]:
        try:
            file = self._published.read(code)
            if file is None or not file.features:
                return ()
            if file.format != PUBLISHED_FORMAT:
                raise _Failure(
                    f"el fichero publicado no está en el formato {PUBLISHED_FORMAT}; "
                    f"{REPUBLISH_HINT}"
                )
            return reviewable_indicios(file)
        except PublishedIndicioFileError as error:
            raise _Failure(f"{error}; {REPUBLISH_HINT}") from error
        except InvalidIndicioError as error:
            raise _Failure(f"fichero publicado no válido: {error}; {REPUBLISH_HINT}") from error

    def _candidate_fingerprints(self, code: str) -> dict[str, str]:
        try:
            current = self._candidates.fingerprints(code)
        except CandidateFingerprintFileError as error:
            raise _Failure(f"huellas de candidatos no válidas: {error.detail}") from error
        return {} if current is None else current.as_dict()

    def _import(self, export: FieldCheckExport, stale_policy: StalePolicy) -> FieldMunicipalImport:
        code = export.municipality_code
        wants_indicios = any(r.collection == "indicios" for r in export.records)
        wants_candidates = any(r.collection == "candidatos" for r in export.records)
        items = self._published_items(code) if wants_indicios else ()
        candidates = self._candidate_fingerprints(code) if wants_candidates else {}
        fingerprints: dict[tuple[str, str], str] = {
            ("indicios", i.tramo_id): indicio_fingerprint(i) for i in items
        }
        fingerprints.update(
            {("candidatos", candidate_id): sha for candidate_id, sha in candidates.items()}
        )
        public_indicio = {i.tramo_id: i.indicio for i in items}
        split = split_by_fingerprint([(r.key, r.fingerprint) for r in export.records], fingerprints)
        records = export.records
        if stale_policy == "fallar":
            if split.missing or split.stale:
                parts = []
                if split.stale:
                    parts.append(
                        "huella distinta de la actual: "
                        + ", ".join(f"{c}/{i}" for c, i in split.stale)
                    )
                if split.missing:
                    parts.append(
                        "elementos que ya no están: "
                        + ", ".join(f"{c}/{i}" for c, i in split.missing)
                    )
                raise _Failure("; ".join(parts) + f"; {FIELD_REEXPORT_HINT}")
        else:
            current_keys = set(split.current)
            records = tuple(r for r in records if r.key in current_keys)
        try:
            existing = self._checks.checks(code).checks
        except FieldCheckFileError as error:
            raise _Failure(f"fichero de campo no válido: {error.detail}") from error
        self._check_aliases(records, existing)
        merged = self._merge(records, public_indicio, existing)
        aliases = {m.file.reviewer for m in merged}
        final = tuple(c for c in existing if c.checked_by not in aliases) + tuple(
            c for m in merged for c in m.file.checks
        )
        self._reconcile(code, items, final)
        warnings = [
            f"aviso {code}: {name}: campo/{m.file.reviewer}.json tiene una entrada "
            "posterior a la exportada; se conserva"
            for m in merged
            for name, outcome in m.outcomes
            if outcome == "conservada"
        ]
        changed = [m.file for m in merged if m.changed]
        if changed:
            try:
                self._sink.write_reviewer_files(code, changed)
            except FieldCheckSinkError as error:
                raise _Failure(error.detail) from error
        return FieldMunicipalImport(
            municipality_code=code,
            records=len(records),
            files_written=len(changed),
            counts=_count(merged),
            warnings=tuple(warnings),
            with_photos=export.summary.with_photos,
            stale=tuple(f"{c}/{i}" for c, i in split.stale),
            missing=tuple(f"{c}/{i}" for c, i in split.missing),
        )

    def _reconcile(
        self,
        code: str,
        items: tuple[ReviewableIndicio, ...],
        final: Sequence[FieldCheck],
    ) -> None:
        """El conjunto final cumple `reconcile_field_checks` (una por revisora y elemento, el
        `indicio` del tramo publicado). Los candidatos no intervienen en lo que puede
        fallar (solo en los huérfanos, que aquí no se usan)."""
        if any(c.collection == "indicios" for c in final) and not items:
            items = self._published_items(code)
        try:
            reconcile_field_checks(code, items, None, FieldCheckSet(tuple(final)))
        except InvalidFieldCheckError as error:
            raise _Failure(str(error)) from error

    @staticmethod
    def _check_aliases(
        records: Sequence[ExportedFieldRecord], existing: Sequence[FieldCheck]
    ) -> None:
        """Un alias que solo coincide sin distinguir mayúsculas con el de otro fichero de
        `campo/<ine>/`, o dos alias de la exportación que solo difieren en ellas."""
        aliases = {r.reviewer for r in records}
        if len({github_user_key(a) for a in aliases}) != len(aliases):
            raise _Failure("dos alias de la exportación solo se distinguen por las mayúsculas")
        files = {c.checked_by for c in existing}
        for alias in aliases:
            for name in files:
                if github_user_key(name) == github_user_key(alias) and name != alias:
                    raise _Failure(
                        "un alias de la exportación coincide sin distinguir mayúsculas con "
                        "otro fichero de campo/"
                    )

    @staticmethod
    def _merge(
        records: Sequence[ExportedFieldRecord],
        public_indicio: dict[str, str],
        existing: Sequence[FieldCheck],
    ) -> tuple[MergedFieldCheckFile, ...]:
        by_alias: dict[str, list[FieldCheck]] = {}
        for record in records:
            indicio = (
                public_indicio.get(record.element_id) if record.collection == "indicios" else None
            )
            try:
                check = to_field_check(record, indicio)
            except InvalidFieldExportError as error:
                raise _Failure(str(error)) from error
            by_alias.setdefault(record.reviewer, []).append(check)
        merged: list[MergedFieldCheckFile] = []
        for alias in sorted(by_alias):
            current = [c for c in existing if c.checked_by == alias]
            try:
                merged.append(merge_field_check_file(alias, current, by_alias[alias]))
            except InvalidFieldExportError as error:
                raise _Failure(str(error)) from error
        return tuple(merged)

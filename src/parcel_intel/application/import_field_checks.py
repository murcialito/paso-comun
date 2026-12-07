"""Importar las comprobaciones de campo exportadas del backoffice a
`curated/campo/<ine>/<alias>.json` — historia #658, ADR 0123 §6 (patrón de #418 y #566).

Por municipio, todo o nada: se valida la exportación, la huella actual de cada elemento
(`indicio_fingerprint` sobre el fichero publicado de hoy y `candidate_fingerprint` sobre el
fichero interno de candidatos), lo que ya hay en `curated/campo/` (con el mismo lector que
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
from parcel_intel.domain.candidate_review import candidate_fingerprint
from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.field_check import (
    FieldCheck,
    FieldCheckSet,
    InvalidFieldCheckError,
    reconcile_field_checks,
)
from parcel_intel.domain.field_check_import import (
    FIELD_REEXPORT_HINT,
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
from parcel_intel.domain.review_import import ImportOutcome
from parcel_intel.ports.cut_candidate_source import CutCandidateSource
from parcel_intel.ports.errors import (
    CutCandidateFileError,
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
        candidates: CutCandidateSource,
        checks: FieldCheckSource,
        sink: FieldCheckSink,
    ) -> None:
        self._exports = exports
        self._published = published
        self._candidates = candidates
        self._checks = checks
        self._sink = sink

    def execute(
        self, municipality_codes: Sequence[str], entries: Sequence[str]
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
                imported.append(self._import(found[0]))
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

    def _candidate_list(self, code: str) -> tuple[CutCandidate, ...] | None:
        try:
            report = self._candidates.get_report(code)
        except CutCandidateFileError as error:
            raise _Failure(f"fichero interno de candidatos no válido: {error.detail}") from error
        return None if report is None else report.candidates

    def _import(self, export: FieldCheckExport) -> FieldMunicipalImport:
        code = export.municipality_code
        wants_indicios = any(r.collection == "indicios" for r in export.records)
        wants_candidates = any(r.collection == "candidatos" for r in export.records)
        items = self._published_items(code) if wants_indicios else ()
        candidates = self._candidate_list(code) if wants_candidates else None
        fingerprints: dict[tuple[str, str], str] = {
            ("indicios", i.tramo_id): indicio_fingerprint(i) for i in items
        }
        fingerprints.update(
            {("candidatos", c.candidate_id): candidate_fingerprint(c) for c in candidates or ()}
        )
        public_indicio = {i.tramo_id: i.indicio for i in items}
        missing = sorted({r.key for r in export.records if r.key not in fingerprints})
        stale = sorted(
            {
                r.key
                for r in export.records
                if r.key in fingerprints and r.fingerprint != fingerprints[r.key]
            }
        )
        if missing or stale:
            parts = []
            if stale:
                parts.append(
                    "huella distinta de la actual: " + ", ".join(f"{c}/{i}" for c, i in stale)
                )
            if missing:
                parts.append(
                    "elementos que ya no están: " + ", ".join(f"{c}/{i}" for c, i in missing)
                )
            raise _Failure("; ".join(parts) + f"; {FIELD_REEXPORT_HINT}")
        try:
            existing = self._checks.checks(code).checks
        except FieldCheckFileError as error:
            raise _Failure(f"fichero de campo no válido: {error.detail}") from error
        self._check_aliases(export, existing)
        merged = self._merge(export, public_indicio, existing)
        aliases = {m.file.reviewer for m in merged}
        final = tuple(c for c in existing if c.checked_by not in aliases) + tuple(
            c for m in merged for c in m.file.checks
        )
        self._reconcile(code, items, candidates, final)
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
            records=len(export.records),
            files_written=len(changed),
            counts=_count(merged),
            warnings=tuple(warnings),
            with_photos=export.summary.with_photos,
        )

    def _reconcile(
        self,
        code: str,
        items: tuple[ReviewableIndicio, ...],
        candidates: tuple[CutCandidate, ...] | None,
        final: Sequence[FieldCheck],
    ) -> None:
        """El conjunto final cumple `reconcile_field_checks` (una por revisora y elemento, el
        `indicio` del tramo publicado). Se leen solo las fuentes que ese conjunto necesita."""
        if any(c.collection == "indicios" for c in final) and not items:
            items = self._published_items(code)
        if any(c.collection == "candidatos" for c in final) and candidates is None:
            candidates = self._candidate_list(code)
        try:
            reconcile_field_checks(code, items, candidates, FieldCheckSet(tuple(final)))
        except InvalidFieldCheckError as error:
            raise _Failure(str(error)) from error

    @staticmethod
    def _check_aliases(export: FieldCheckExport, existing: Sequence[FieldCheck]) -> None:
        """Un alias que solo coincide sin distinguir mayúsculas con el de otro fichero de
        `campo/<ine>/`, o dos alias de la exportación que solo difieren en ellas."""
        aliases = {r.reviewer for r in export.records}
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
        export: FieldCheckExport,
        public_indicio: dict[str, str],
        existing: Sequence[FieldCheck],
    ) -> tuple[MergedFieldCheckFile, ...]:
        by_alias: dict[str, list[FieldCheck]] = {}
        for record in export.records:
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

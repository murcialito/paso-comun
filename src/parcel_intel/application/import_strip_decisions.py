"""Importar las decisiones de franjas exportadas del backoffice a
`curated/franjas/<ine>/revisiones/<alias>.json` — historia #775, ADR de #769 (patrón de
`import_indicio_decisions.py`, #566, y del ADR 0094).

Por municipio, todo o nada: se valida la exportación, la huella actual de cada franja (la del
índice de paquetes o la de los ficheros internos, según el port), lo que ya hay en `curated/`
(con el mismo lector que `revision-franja`), los alias que solo se distinguen por las mayúsculas
y la resolución final de cada franja; solo entonces se escribe. Sin red, sin reloj, sin LLM.
Ningún mensaje repite un valor del fichero: solo campos, posiciones, `franja_id` y valores
cerrados.
"""

from collections.abc import Mapping, Sequence

from parcel_intel.application.import_backoffice_decisions import (
    FailedEntry,
    FailedMunicipality,
    ImportCounts,
    ImportResult,
    MunicipalImport,
)
from parcel_intel.application.list_strip_reviews import ListStripReviewsUseCase
from parcel_intel.domain.human_review import github_user_key
from parcel_intel.domain.review_import import ImportOutcome, StalePolicy, split_by_fingerprint
from parcel_intel.domain.review_resolution import ReviewResolutionError, resolve_reviews
from parcel_intel.domain.strip_review import StripReview, StripReviewSet
from parcel_intel.domain.strip_review_import import (
    ExportedStripDecision,
    InvalidStripExportError,
    MergedStripReviewerFile,
    StripBackofficeExport,
    merge_strip_reviewer_file,
    to_strip_review,
)
from parcel_intel.ports.errors import (
    StripExportFileError,
    StripFingerprintFileError,
    StripReviewFileError,
    StripReviewSinkError,
)
from parcel_intel.ports.strip_export_source import StripExportSource
from parcel_intel.ports.strip_fingerprint_source import StripFingerprintSource
from parcel_intel.ports.strip_review_sink import StripReviewSink
from parcel_intel.ports.strip_review_source import StripReviewSource

REEXPORT_HINT = "vuelve a armar el backoffice, decidir y exportar"

__all__ = [
    "FailedEntry",
    "FailedMunicipality",
    "ImportCounts",
    "ImportResult",
    "ImportStripDecisionsUseCase",
    "ListedStripFingerprints",
    "MunicipalImport",
]


class _Failure(Exception):
    """Motivo de fallo de un municipio, ya sin valores."""


class ListedStripFingerprints:
    """Implementa `StripFingerprintSource` con los ficheros internos de hoy: las huellas que da
    `revision-franja` (`ListStripReviewsUseCase`). Es la fuente del flujo local (CA2 de #775)."""

    def __init__(self, listing: ListStripReviewsUseCase) -> None:
        self._listing = listing

    def fingerprints(self, municipality_code: str) -> Mapping[str, str] | None:
        (listing,) = self._listing.execute([municipality_code])
        if listing.outcome == "fallo":
            raise StripFingerprintFileError(
                municipality_code, listing.error or "no se pudieron leer los ficheros internos"
            )
        if listing.state is None:
            return {}
        return {i.indicio.key: i.fingerprint for i in listing.state.indicios}


def _count(merged: Sequence[MergedStripReviewerFile]) -> ImportCounts:
    outcomes: list[ImportOutcome] = [o for m in merged for _, o in m.outcomes]
    return ImportCounts(
        new=outcomes.count("nueva"),
        updated=outcomes.count("actualizada"),
        unchanged=outcomes.count("sin_cambios"),
        kept=outcomes.count("conservada"),
    )


class ImportStripDecisionsUseCase:
    def __init__(
        self,
        exports: StripExportSource,
        fingerprints: StripFingerprintSource,
        reviews: StripReviewSource,
        sink: StripReviewSink,
    ) -> None:
        self._exports = exports
        self._fingerprints = fingerprints
        self._reviews = reviews
        self._sink = sink

    def execute(
        self,
        municipality_codes: Sequence[str],
        entries: Sequence[str],
        stale_policy: StalePolicy = "fallar",
    ) -> ImportResult:
        codes = tuple(dict.fromkeys(municipality_codes))
        failed_entries: list[FailedEntry] = []
        by_code: dict[str, list[StripBackofficeExport]] = {}
        for position, entry in enumerate(entries, start=1):
            try:
                export = self._exports.read(entry)
            except StripExportFileError as error:
                failed_entries.append(FailedEntry(position, error.detail))
                continue
            except InvalidStripExportError as error:
                failed_entries.append(FailedEntry(position, str(error)))
                continue
            if export.municipality_code not in codes:
                failed_entries.append(
                    FailedEntry(position, "municipio no coincide con --municipio")
                )
                continue
            by_code.setdefault(export.municipality_code, []).append(export)
        imported: list[MunicipalImport] = []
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
        return ImportResult(tuple(imported), tuple(failed_entries), tuple(failed))

    def _current_fingerprints(self, code: str) -> Mapping[str, str]:
        try:
            found = self._fingerprints.fingerprints(code)
        except StripFingerprintFileError as error:
            raise _Failure(f"huellas de las franjas no válidas: {error.detail}") from error
        except StripReviewFileError as error:
            raise _Failure(f"fichero de revisión no válido: {error.detail}") from error
        if found is None:
            raise _Failure(
                f"sin índice de paquetes de franjas ni ficheros de origen; {REEXPORT_HINT}"
            )
        return found

    def _import(self, export: StripBackofficeExport, stale_policy: StalePolicy) -> MunicipalImport:
        code = export.municipality_code
        fingerprints = self._current_fingerprints(code)
        split = split_by_fingerprint(
            [(d.franja_id, d.franja_sha256) for d in export.decisions], fingerprints
        )
        decisions = export.decisions
        if stale_policy == "fallar":
            if split.missing or split.stale:
                parts = []
                if split.stale:
                    parts.append("huella distinta de la vigente: " + ", ".join(split.stale))
                if split.missing:
                    parts.append("franjas que ya no están: " + ", ".join(split.missing))
                raise _Failure("; ".join(parts) + f"; {REEXPORT_HINT}")
        else:
            decisions = tuple(
                d for d in decisions if fingerprints.get(d.franja_id) == d.franja_sha256
            )
        try:
            review_set = self._reviews.reviews(code)
        except StripReviewFileError as error:
            raise _Failure(f"fichero de revisión no válido: {error.detail}") from error
        self._check_aliases(decisions, review_set.reviews)
        merged = self._merge(decisions, review_set.reviews)
        aliases = {m.file.reviewer for m in merged}
        final = tuple(r for r in review_set.reviews if r.reviewed_by not in aliases) + tuple(
            r for m in merged for r in m.file.reviews
        )
        warnings = self._warnings(code, export, decisions, final, fingerprints, review_set, merged)
        changed = [m.file for m in merged if m.changed]
        if changed:
            try:
                self._sink.write_reviewer_files(code, changed)
            except StripReviewSinkError as error:
                raise _Failure(error.detail) from error
        return MunicipalImport(
            municipality_code=code,
            decisions=len(decisions),
            files_written=len(changed),
            counts=_count(merged),
            warnings=tuple(warnings),
            stale=split.stale,
            missing=split.missing,
        )

    @staticmethod
    def _warnings(
        code: str,
        export: StripBackofficeExport,
        decisions: Sequence[ExportedStripDecision],
        final: Sequence[StripReview],
        fingerprints: Mapping[str, str],
        review_set: StripReviewSet,
        merged: Sequence[MergedStripReviewerFile],
    ) -> list[str]:
        roster = review_set.roster
        warnings = [
            f"aviso {code}: {franja}: revisiones/{m.file.reviewer}.json tiene una entrada "
            "posterior a la exportada; se conserva"
            for m in merged
            for franja, outcome in m.outcomes
            if outcome == "conservada"
        ]
        roster_regime = "doble" if roster.double_required() else "transicion"
        if export.regime != roster_regime:
            warnings.append(
                f"aviso {code}: régimen de la exportación {export.regime}, "
                f"revisoras.json {roster_regime}"
            )
        modes = {d.franja_id: d.mode for d in decisions}
        for franja_id in sorted(modes):
            group = tuple(r for r in final if r.key == franja_id)
            try:
                status, _, mode = resolve_reviews(group, fingerprints[franja_id], roster)
            except ReviewResolutionError as error:
                raise _Failure(f"{franja_id}: {error}") from error
            if status not in ("approved", "rejected") or mode != modes[franja_id]:
                warnings.append(
                    f"aviso {code}: {franja_id}: estado {status} modalidad {mode or '-'}; "
                    f"la exportación dice {modes[franja_id]}"
                )
        return warnings

    @staticmethod
    def _check_aliases(
        decisions: Sequence[ExportedStripDecision], existing: Sequence[StripReview]
    ) -> None:
        """Un alias que solo coincide sin distinguir mayúsculas con el de otro fichero de
        `revisiones/`, o dos alias de la exportación que solo difieren en ellas."""
        aliases = {d.reviewer for d in decisions}
        if len({github_user_key(a) for a in aliases}) != len(aliases):
            raise _Failure("dos alias de la exportación solo se distinguen por las mayúsculas")
        files = {r.reviewed_by for r in existing}
        for alias in aliases:
            for name in files:
                if github_user_key(name) == github_user_key(alias) and name != alias:
                    raise _Failure(
                        "un alias de la exportación coincide sin distinguir mayúsculas con "
                        "otro fichero de revisiones/"
                    )

    @staticmethod
    def _merge(
        decisions: Sequence[ExportedStripDecision], existing: Sequence[StripReview]
    ) -> tuple[MergedStripReviewerFile, ...]:
        by_alias: dict[str, list[StripReview]] = {}
        for decision in decisions:
            by_alias.setdefault(decision.reviewer, []).append(to_strip_review(decision))
        merged: list[MergedStripReviewerFile] = []
        for alias in sorted(by_alias):
            current = [r for r in existing if r.reviewed_by == alias]
            try:
                merged.append(merge_strip_reviewer_file(alias, current, by_alias[alias]))
            except InvalidStripExportError as error:
                raise _Failure(str(error)) from error
        return tuple(merged)

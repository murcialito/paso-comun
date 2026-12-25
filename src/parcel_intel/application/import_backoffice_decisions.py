"""Importar las decisiones exportadas del backoffice a `revisiones/<alias>.json` —
historia #418, ADR 0094 (desarrolla el §5 del ADR 0078).

Por municipio, todo o nada: se valida la exportación, la huella actual de cada candidato, lo
que ya hay en `curated/` (con el mismo lector que `revision-candidatos`), los choques con
revisiones heredadas o con mayúsculas, y el conjunto final con `resolve_reviews`; solo entonces se
escribe. Sin red, sin reloj, sin LLM. Ningún mensaje repite un valor del fichero: solo
campos, posiciones, `candidate_id` y valores cerrados.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from parcel_intel.domain.backoffice_export import (
    BackofficeExport,
    ExportedDecision,
    ImportOutcome,
    InvalidBackofficeExportError,
    MergedReviewerFile,
    merge_reviewer_file,
    to_candidate_review,
)
from parcel_intel.domain.candidate_review import (
    CANDIDATE_QUALIFIERS,
    CandidateReview,
    CandidateReviewSet,
    InvalidCandidateReviewError,
    resolve_reviews,
    transferred_candidate_reviews,
)
from parcel_intel.domain.human_review import github_user_key
from parcel_intel.domain.review_import import (
    CarriedReviewView,
    InvalidReviewImportError,
    StalePolicy,
    check_export_mode,
    split_by_fingerprint,
)
from parcel_intel.ports.backoffice_export_source import BackofficeExportSource
from parcel_intel.ports.candidate_fingerprint_source import CandidateFingerprintSource
from parcel_intel.ports.candidate_review_sink import CandidateReviewSink
from parcel_intel.ports.candidate_review_source import CandidateReviewSource
from parcel_intel.ports.errors import (
    BackofficeExportFileError,
    CandidateFingerprintFileError,
    CandidateReviewFileError,
    CandidateReviewSinkError,
)


@dataclass(frozen=True)
class ImportCounts:
    new: int = 0
    updated: int = 0
    unchanged: int = 0
    kept: int = 0


@dataclass(frozen=True)
class MunicipalImport:
    municipality_code: str
    decisions: int  # len(export.decisions)
    files_written: int  # ficheros con alguna nueva o actualizada
    counts: ImportCounts
    warnings: tuple[str, ...]  # sin valores libres (CA6, CA10)
    stale: tuple[str, ...] = ()  # candidate_id de decisiones saltadas por huella caducada (#709)
    missing: tuple[str, ...] = ()  # candidate_id de decisiones de candidatos que ya no existen
    # Por calificativo de la lista cerrada, cuántas decisiones importadas lo llevan (#760 en
    # indicios, todos; #839 en candidatos, solo los que aparecen: sin calificativos la salida de
    # siempre).
    qualifiers: tuple[tuple[str, int], ...] = ()
    # Por motivo de rechazo de la lista cerrada, cuántos rechazos importados lo llevan (#1047, solo
    # indicios y solo los que aparecen: sin motivos la salida es la de siempre).
    rejection_reasons: tuple[tuple[str, int], ...] = ()


def _qualifier_counts(decisions: Sequence[ExportedDecision]) -> tuple[tuple[str, int], ...]:
    """(calificativo, decisiones importadas que lo llevan), en el orden de la lista cerrada y
    solo los que aparecen (#839)."""
    counts = ((q, sum(1 for d in decisions if q in d.qualifiers)) for q in CANDIDATE_QUALIFIERS)
    return tuple((q, n) for q, n in counts if n)


@dataclass(frozen=True)
class FailedEntry:
    position: int  # 1-based, la de `--entrada`
    reason: str


@dataclass(frozen=True)
class FailedMunicipality:
    municipality_code: str
    reason: str


@dataclass(frozen=True)
class ImportResult:
    imported: tuple[MunicipalImport, ...]
    failed_entries: tuple[FailedEntry, ...]
    failed_municipalities: tuple[FailedMunicipality, ...]

    def ok(self) -> bool:
        return not self.failed_entries and not self.failed_municipalities


class _Failure(Exception):
    """Motivo de fallo de un municipio, ya sin valores."""


def _count(merged: Sequence[MergedReviewerFile]) -> ImportCounts:
    outcomes: list[ImportOutcome] = [o for m in merged for _, o in m.outcomes]
    return ImportCounts(
        new=outcomes.count("nueva"),
        updated=outcomes.count("actualizada"),
        unchanged=outcomes.count("sin_cambios"),
        kept=outcomes.count("conservada"),
    )


class ImportBackofficeDecisionsUseCase:
    def __init__(
        self,
        exports: BackofficeExportSource,
        candidates: CandidateFingerprintSource,
        reviews: CandidateReviewSource,
        sink: CandidateReviewSink,
    ) -> None:
        self._exports = exports
        self._candidates = candidates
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
        by_code: dict[str, list[BackofficeExport]] = {}
        for position, entry in enumerate(entries, start=1):
            try:
                export = self._exports.read(entry)
            except BackofficeExportFileError as error:
                failed_entries.append(FailedEntry(position, error.detail))
                continue
            except InvalidBackofficeExportError as error:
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

    def _import(self, export: BackofficeExport, stale_policy: StalePolicy) -> MunicipalImport:
        code = export.municipality_code
        try:
            current = self._candidates.fingerprints(code)
        except CandidateFingerprintFileError as error:
            raise _Failure(f"huellas de candidatos no válidas: {error.detail}") from error
        if current is None:
            raise _Failure("sin huellas de candidatos")
        fingerprints = current.as_dict()
        split = split_by_fingerprint(
            [(d.candidate_id, d.candidate_sha256) for d in export.decisions], fingerprints
        )
        decisions = export.decisions
        if stale_policy == "fallar":
            if split.missing or split.stale:
                parts = []
                if split.stale:
                    parts.append(
                        "huella distinta de la del fichero interno de candidatos: "
                        + ", ".join(split.stale)
                    )
                if split.missing:
                    parts.append("candidatos que ya no existen: " + ", ".join(split.missing))
                raise _Failure("; ".join(parts) + "; vuelve a exportar tras desplegar los paquetes")
        else:
            decisions = tuple(
                d for d in decisions if fingerprints.get(d.candidate_id) == d.candidate_sha256
            )
        try:
            review_set = self._reviews.reviews(code)
        except CandidateReviewFileError as error:
            raise _Failure(f"fichero de revisión no válido: {error.detail}") from error
        self._check_clashes(decisions, review_set.reviews)
        self._check_modes(export, decisions, review_set, fingerprints)
        merged = self._merge(decisions, review_set.reviews)
        aliases = {m.file.reviewer for m in merged}
        final = tuple(
            r
            for r in review_set.reviews
            if not (r.origin == "por_revisora" and r.reviewed_by in aliases)
        ) + tuple(r for m in merged for r in m.file.reviews)
        try:
            resolved = resolve_reviews(
                current,
                CandidateReviewSet(
                    final, review_set.roster, review_set.transfers, review_set.no_transfers
                ),
            )
        except InvalidCandidateReviewError as error:
            raise _Failure(str(error)) from error
        warnings = [
            f"aviso {code}: {cid}: revisiones/{m.file.reviewer}.json tiene una entrada "
            "posterior a la exportada; se conserva"
            for m in merged
            for cid, outcome in m.outcomes
            if outcome == "conservada"
        ]
        roster_regime = "doble" if review_set.roster.double_required() else "transicion"
        if export.regime != roster_regime:
            warnings.append(
                f"aviso {code}: régimen de la exportación {export.regime}, "
                f"revisoras.json {roster_regime}"
            )
        modes = {d.candidate_id: d.mode for d in decisions}
        for item in resolved:
            cid = item.candidate_id
            if cid not in modes:
                continue
            if item.status not in ("approved", "rejected") or item.mode != modes[cid]:
                warnings.append(
                    f"aviso {code}: {cid}: estado {item.status} modalidad {item.mode or '-'}; "
                    f"la exportación dice {modes[cid]}"
                )
        changed = [m.file for m in merged if m.changed]
        if changed:
            try:
                self._sink.write_reviewer_files(code, changed)
            except CandidateReviewSinkError as error:
                raise _Failure(error.detail) from error
        return MunicipalImport(
            municipality_code=code,
            decisions=len(decisions),
            files_written=len(changed),
            counts=_count(merged),
            warnings=tuple(warnings),
            stale=split.stale if stale_policy == "informar" else (),
            missing=split.missing if stale_policy == "informar" else (),
            qualifiers=_qualifier_counts(decisions),
        )

    @staticmethod
    def _check_modes(
        export: BackofficeExport,
        decisions: Sequence[ExportedDecision],
        review_set: CandidateReviewSet,
        fingerprints: Mapping[str, str],
    ) -> None:
        """#944 (ADR 0164): un grupo exportado menor que su modalidad solo vale si las copias
        vigentes que `curated/` traslada a ese candidato lo completan (la tabla de
        `check_export_mode`; por persona gana la exportada)."""
        try:
            arrived = transferred_candidate_reviews(review_set)
        except InvalidCandidateReviewError as error:
            raise _Failure(str(error)) from error
        for candidate_id in sorted({d.candidate_id for d in decisions}):
            group = [d for d in export.decisions if d.candidate_id == candidate_id]
            carried = [
                CarriedReviewView(
                    "aprobado" if copy.status == "approved" else "rechazado",
                    copy.reviewed_by,
                    copy.reviewed_at,
                    group[0].mode,
                )
                for copy, _ in arrived.get(candidate_id, ())
                if copy.reviewed_by is not None
                and copy.reviewed_at is not None
                and copy.candidate_sha256 == fingerprints.get(candidate_id)
            ]
            try:
                check_export_mode(candidate_id, group, export.regime, carried=carried)
            except InvalidReviewImportError as error:
                raise _Failure(str(error)) from error

    @staticmethod
    def _check_clashes(
        decisions: Sequence[ExportedDecision], existing: Sequence[CandidateReview]
    ) -> None:
        """CA9: una revisión heredada de la misma persona sobre el mismo candidato, o un alias
        que solo coincide sin distinguir mayúsculas con el de otro fichero de `revisiones/`."""
        inherited = sorted(
            {
                d.candidate_id
                for d in decisions
                for r in existing
                if r.origin == "heredada"
                and r.candidate_id == d.candidate_id
                and r.reviewed_by is not None
                and github_user_key(r.reviewed_by) == github_user_key(d.reviewer)
            }
        )
        if inherited:
            raise _Failure(
                "revision.json ya tiene una revisión heredada de la misma persona: "
                + ", ".join(inherited)
                + "; retírala a mano en una PR antes de importar"
            )
        aliases = {d.reviewer for d in decisions}
        if len({github_user_key(a) for a in aliases}) != len(aliases):
            raise _Failure("dos alias de la exportación solo se distinguen por las mayúsculas")
        files = {r.reviewed_by for r in existing if r.origin == "por_revisora" and r.reviewed_by}
        for decision in decisions:
            for name in files:
                if (
                    github_user_key(name) == github_user_key(decision.reviewer)
                    and name != decision.reviewer
                ):
                    raise _Failure(
                        "un alias de la exportación coincide sin distinguir mayúsculas con "
                        "otro fichero de revisiones/"
                    )

    @staticmethod
    def _merge(
        decisions: Sequence[ExportedDecision], existing: Sequence[CandidateReview]
    ) -> tuple[MergedReviewerFile, ...]:
        by_alias: dict[str, list[CandidateReview]] = {}
        for decision in decisions:
            by_alias.setdefault(decision.reviewer, []).append(to_candidate_review(decision))
        merged: list[MergedReviewerFile] = []
        for alias in sorted(by_alias):
            current = [r for r in existing if r.origin == "por_revisora" and r.reviewed_by == alias]
            try:
                merged.append(merge_reviewer_file(alias, current, by_alias[alias]))
            except InvalidBackofficeExportError as error:
                raise _Failure(str(error)) from error
        return tuple(merged)

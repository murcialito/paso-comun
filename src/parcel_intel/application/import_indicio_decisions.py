"""Importar las decisiones de indicios exportadas del backoffice a
`curated/indicios/<ine>/revisiones/<alias>.json` — historia #566, ADR de #513 §9 (patrón del
ADR 0094, historia #418).

Por municipio, todo o nada: se valida la exportación, la huella actual de cada tramo (la de
`indicio_fingerprint` sobre el fichero publicado de hoy), lo que ya hay en `curated/` (con el
mismo lector que `revision-indicios`), los alias que solo se distinguen por las mayúsculas y el
conjunto final con `reconcile_indicios`; solo entonces se escribe. Nunca toca los candidatos.
Sin red, sin reloj, sin LLM. Ningún mensaje repite un valor del fichero: solo campos,
posiciones, `tramo_id` y valores cerrados.
"""

from collections.abc import Mapping, Sequence

from parcel_intel.application.import_backoffice_decisions import (
    FailedEntry,
    FailedMunicipality,
    ImportCounts,
    ImportResult,
    MunicipalImport,
)
from parcel_intel.domain.human_review import github_user_key
from parcel_intel.domain.indicio_backoffice_export import (
    ExportedIndicioDecision,
    IndicioBackofficeExport,
    InvalidIndicioExportError,
    MergedIndicioReviewerFile,
    merge_indicio_reviewer_file,
    to_indicio_review,
)
from parcel_intel.domain.indicio_package import (
    InvalidIndicioError,
    ReviewableIndicio,
    indicio_fingerprint,
    reviewable_indicios,
)
from parcel_intel.domain.indicio_review import (
    INDICIO_QUALIFIERS,
    INDICIO_REJECTION_REASONS,
    IndicioReview,
    IndicioReviewSet,
    InvalidIndicioReviewError,
    reconcile_indicios,
    transferred_indicio_reviews,
)
from parcel_intel.domain.published_stretches import PUBLISHED_FORMAT
from parcel_intel.domain.review_import import (
    CarriedReviewView,
    ImportOutcome,
    InvalidReviewImportError,
    StalePolicy,
    check_export_mode,
    split_by_fingerprint,
)
from parcel_intel.ports.errors import (
    IndicioExportFileError,
    IndicioReviewFileError,
    IndicioReviewSinkError,
    PublishedIndicioFileError,
)
from parcel_intel.ports.indicio_export_source import IndicioExportSource
from parcel_intel.ports.indicio_review_sink import IndicioReviewSink
from parcel_intel.ports.indicio_review_source import IndicioReviewSource
from parcel_intel.ports.published_indicio_source import PublishedIndicioSource

REEXPORT_HINT = "vuelve a armar el backoffice, decidir y exportar"
REPUBLISH_HINT = "vuelve a publicar con publicar-discrepancias"

__all__ = [
    "FailedEntry",
    "FailedMunicipality",
    "ImportCounts",
    "ImportIndicioDecisionsUseCase",
    "ImportResult",
    "MunicipalImport",
]


class _Failure(Exception):
    """Motivo de fallo de un municipio, ya sin valores."""


def _count(merged: Sequence[MergedIndicioReviewerFile]) -> ImportCounts:
    outcomes: list[ImportOutcome] = [o for m in merged for _, o in m.outcomes]
    return ImportCounts(
        new=outcomes.count("nueva"),
        updated=outcomes.count("actualizada"),
        unchanged=outcomes.count("sin_cambios"),
        kept=outcomes.count("conservada"),
    )


class ImportIndicioDecisionsUseCase:
    def __init__(
        self,
        exports: IndicioExportSource,
        published: PublishedIndicioSource,
        reviews: IndicioReviewSource,
        sink: IndicioReviewSink,
    ) -> None:
        self._exports = exports
        self._published = published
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
        by_code: dict[str, list[IndicioBackofficeExport]] = {}
        for position, entry in enumerate(entries, start=1):
            try:
                export = self._exports.read(entry)
            except IndicioExportFileError as error:
                failed_entries.append(FailedEntry(position, error.detail))
                continue
            except InvalidIndicioExportError as error:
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

    def _import(
        self, export: IndicioBackofficeExport, stale_policy: StalePolicy
    ) -> MunicipalImport:
        code = export.municipality_code
        items = self._published_items(code)
        fingerprints = {i.tramo_id: indicio_fingerprint(i) for i in items}
        indicios = {i.tramo_id: i.indicio for i in items}
        # Un rechazo sobre un tramo de origen de una feature unida, con su huella de origen, sigue
        # al tramo unido (#759, ADR 0133 §6): se guarda con el `tramo` y el `indicio` de origen y no
        # cuenta como caducado ni ausente en ningún modo.
        origins = {
            (o.tramo_id, o.fingerprint): (o.indicio_id, i.tramo_id)
            for i in items
            for o in i.origins
        }
        inherited = tuple(
            d
            for d in export.decisions
            if d.decision == "rechazado" and (d.tramo_id, d.tramo_sha256) in origins
        )
        rest = tuple(d for d in export.decisions if d not in inherited)
        split = split_by_fingerprint([(d.tramo_id, d.tramo_sha256) for d in rest], fingerprints)
        decisions = rest
        if stale_policy == "fallar":
            if split.missing or split.stale:
                parts = []
                if split.stale:
                    parts.append(
                        "huella distinta de la del fichero publicado: " + ", ".join(split.stale)
                    )
                if split.missing:
                    parts.append("tramos que ya no están publicados: " + ", ".join(split.missing))
                raise _Failure("; ".join(parts) + f"; {REEXPORT_HINT}")
        else:
            decisions = tuple(
                d for d in decisions if fingerprints.get(d.tramo_id) == d.tramo_sha256
            )
        try:
            review_set = self._reviews.reviews(code)
        except IndicioReviewFileError as error:
            raise _Failure(f"fichero de revisión no válido: {error.detail}") from error
        pairs = tuple((d, indicios[d.tramo_id]) for d in decisions) + tuple(
            (d, origins[(d.tramo_id, d.tramo_sha256)][0]) for d in inherited
        )
        decisions = tuple(d for d, _ in pairs)
        self._check_aliases(decisions, review_set.reviews)
        self._check_modes(export, decisions, review_set, fingerprints)
        merged = self._merge(pairs, review_set.reviews)
        aliases = {m.file.reviewer for m in merged}
        final = tuple(r for r in review_set.reviews if r.reviewed_by not in aliases) + tuple(
            r for m in merged for r in m.file.reviews
        )
        try:
            state = reconcile_indicios(
                code,
                items,
                IndicioReviewSet(
                    final, review_set.roster, review_set.transfers, review_set.no_transfers
                ),
            )
        except InvalidIndicioReviewError as error:
            raise _Failure(str(error)) from error
        warnings = [
            f"aviso {code}: {tramo}: revisiones/{m.file.reviewer}.json tiene una entrada "
            "posterior a la exportada; se conserva"
            for m in merged
            for tramo, outcome in m.outcomes
            if outcome == "conservada"
        ]
        roster_regime = "doble" if review_set.roster.double_required() else "transicion"
        if export.regime != roster_regime:
            warnings.append(
                f"aviso {code}: régimen de la exportación {export.regime}, "
                f"revisoras.json {roster_regime}"
            )
        modes = {d.tramo_id: d.mode for d in decisions if d not in inherited}
        for d in inherited:  # el aviso se compara contra el estado de la feature unida
            modes.setdefault(origins[(d.tramo_id, d.tramo_sha256)][1], d.mode)
        for item in state.indicios:
            tramo = item.tramo_id
            if tramo not in modes:
                continue
            if item.status not in ("approved", "rejected") or item.mode != modes[tramo]:
                warnings.append(
                    f"aviso {code}: {tramo}: estado {item.status} modalidad {item.mode or '-'}; "
                    f"la exportación dice {modes[tramo]}"
                )
        changed = [m.file for m in merged if m.changed]
        if changed:
            try:
                self._sink.write_reviewer_files(code, changed)
            except IndicioReviewSinkError as error:
                raise _Failure(error.detail) from error
        return MunicipalImport(
            municipality_code=code,
            decisions=len(decisions),
            files_written=len(changed),
            counts=_count(merged),
            warnings=tuple(warnings),
            stale=split.stale,
            missing=split.missing,
            qualifiers=tuple(
                (q, sum(1 for d in decisions if q in d.qualifiers)) for q in INDICIO_QUALIFIERS
            ),
            rejection_reasons=tuple(
                (r, n)
                for r in INDICIO_REJECTION_REASONS
                if (n := sum(1 for d in decisions if d.rejection_reason == r)) > 0
            ),
        )

    @staticmethod
    def _check_modes(
        export: IndicioBackofficeExport,
        decisions: Sequence[ExportedIndicioDecision],
        review_set: IndicioReviewSet,
        fingerprints: Mapping[str, str],
    ) -> None:
        """#944 (ADR 0164): un grupo exportado menor que su modalidad solo vale si las copias
        vigentes que `curated/` traslada a ese tramo lo completan (la tabla de
        `check_export_mode`; por persona gana la exportada)."""
        try:
            arrived = transferred_indicio_reviews(review_set)
        except InvalidIndicioReviewError as error:
            raise _Failure(str(error)) from error
        for tramo_id in sorted({d.tramo_id for d in decisions}):
            group = [d for d in export.decisions if d.tramo_id == tramo_id]
            carried = [
                CarriedReviewView(
                    "aprobado" if copy.status == "approved" else "rechazado",
                    copy.reviewed_by,
                    copy.reviewed_at,
                    group[0].mode,
                )
                for copy, _ in arrived.get(tramo_id, ())
                if copy.indicio_sha256 == fingerprints.get(tramo_id)
            ]
            try:
                check_export_mode(tramo_id, group, export.regime, noun="tramo", carried=carried)
            except InvalidReviewImportError as error:
                raise _Failure(str(error)) from error

    @staticmethod
    def _check_aliases(
        decisions: Sequence[ExportedIndicioDecision], existing: Sequence[IndicioReview]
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
        pairs: Sequence[tuple[ExportedIndicioDecision, str]],
        existing: Sequence[IndicioReview],
    ) -> tuple[MergedIndicioReviewerFile, ...]:
        """`pairs`: cada decisión con el id de indicio que se guarda (el publicado o, en un rechazo
        heredado, el de su origen)."""
        by_alias: dict[str, list[IndicioReview]] = {}
        for decision, indicio in pairs:
            by_alias.setdefault(decision.reviewer, []).append(to_indicio_review(decision, indicio))
        merged: list[MergedIndicioReviewerFile] = []
        for alias in sorted(by_alias):
            current = [r for r in existing if r.reviewed_by == alias]
            try:
                merged.append(merge_indicio_reviewer_file(alias, current, by_alias[alias]))
            except InvalidIndicioExportError as error:
                raise _Failure(str(error)) from error
        return tuple(merged)

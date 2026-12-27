"""Caso de uso `cerrar-tanda` — historia #1081, hija 4 de #1077 (ADR 0179 §3 a §5 y §7).

Lleva a `curated/` las decisiones de una tanda en `revision`: las directas sobre los ids del
índice desplegado, las raíces (decisiones de R2 sobre ids de despliegues anteriores, con su id,
su huella y su `indicio` de origen) y el mapa de la tanda como pasos `traslado_revision@1`.
Todo o nada por **tanda**: se lee y valida todo en memoria (cola cerrada, clasificación, pasos,
modalidad por destino, `transfer_problem` y `reconcile_*` sobre el índice desplegado) y solo
entonces se escribe. Una segunda pasada con la misma entrada no cambia ningún fichero.

La referencia de huellas es `tramo_sha256` del índice desplegado, no `site/datos` (una tanda en
revisión no lo tiene). Sin red, sin reloj (la fecha la da `cli/`), sin LLM. Los mensajes de
fallo son fijos: nunca repiten un id, una huella, un alias ni una ruta.
"""

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Literal

from parcel_intel.domain.field_check import (
    FieldCheck,
    FieldCheckSet,
    InvalidFieldCheckError,
    reconcile_field_checks,
)
from parcel_intel.domain.field_check_import import (
    ExportedFieldRecord,
    FieldCheckExport,
    FieldCheckReviewerFile,
    InvalidFieldExportError,
    merge_field_check_file,
    to_field_check,
)
from parcel_intel.domain.human_review import github_user_key
from parcel_intel.domain.indicio_backoffice_export import (
    ExportedIndicioDecision,
    IndicioBackofficeExport,
    IndicioReviewerFile,
    InvalidIndicioExportError,
    merge_indicio_reviewer_file,
    to_indicio_review,
)
from parcel_intel.domain.indicio_review import (
    IndicioReview,
    IndicioReviewSet,
    InvalidIndicioReviewError,
    reconcile_indicios,
    transferred_indicio_reviews,
)
from parcel_intel.domain.review_import import (
    CarriedReviewView,
    InvalidReviewImportError,
    check_export_mode,
)
from parcel_intel.domain.review_transfer import (
    InvalidReviewTransferError,
    ReviewTransfer,
    ReviewTransferFile,
    TransferElement,
    transfer_problem,
)
from parcel_intel.domain.tanda_closure import (
    InvalidTandaClosureError,
    TandaClassification,
    classify_tanda_decisions,
    closure_transfer_file,
    index_reviewable,
    queue_is_open,
    tanda_closure_steps,
    tanda_queue_informative,
    tanda_queue_open,
)
from parcel_intel.domain.tanda_transfer import (
    InvalidTandaTransferError,
    package_transfer_elements,
    tanda_transfer_index_problems,
    tanda_transfer_problems,
)
from parcel_intel.ports.backoffice_deployment import (
    BackofficeDeploymentDirectory,
    MunicipalPackageFiles,
)
from parcel_intel.ports.errors import (
    FieldCheckExportFileError,
    FieldCheckFileError,
    FieldCheckSinkError,
    IndicioExportFileError,
    IndicioReviewFileError,
    IndicioReviewSinkError,
    ReviewTransferFileError,
    TandaPreviousIndexError,
)
from parcel_intel.ports.field_check_export_source import FieldCheckExportSource
from parcel_intel.ports.field_check_sink import FieldCheckSink
from parcel_intel.ports.field_check_source import FieldCheckSource
from parcel_intel.ports.indicio_export_source import IndicioExportSource
from parcel_intel.ports.indicio_review_sink import IndicioReviewSink
from parcel_intel.ports.indicio_review_source import IndicioReviewSource
from parcel_intel.ports.review_transfer_sink import ReviewTransferSink
from parcel_intel.ports.tanda_previous_index import TandaPreviousIndexSource

NO_INDICIO_EXPORT: Final = "la exportación de indicios no existe o no es válida"
NO_FIELD_EXPORT: Final = "la exportación de campo no existe o no es válida"
MUNICIPALITY_MISMATCH: Final = "una exportación es de otro municipio"
NO_PACKAGES: Final = "el municipio no tiene paquetes de indicios desplegados legibles"
BAD_MAP: Final = "el mapa de traslados de la tanda no pasa la barrera"
BAD_PREVIOUS: Final = "los índices de despliegues anteriores no son legibles"
UNKNOWN_ORIGIN: Final = "una raíz no está en los índices de despliegues anteriores"
MODE_MISMATCH: Final = "la modalidad de un destino no cuadra con las decisiones que le llegan"
ALIAS_CLASH: Final = "dos alias solo se distinguen por las mayúsculas"
BAD_CURATED: Final = "lo que ya hay en curated/ no es legible"
BAD_FINAL: Final = "el conjunto final no pasa la reconciliación"
STALE_FINAL: Final = "queda algún tramo con una aprobación caducada"
BAD_TRANSFERS: Final = "los traslados no valen ante el índice desplegado"
PARTIAL_TRANSFER: Final = "el fichero de traslado de curated/ ya lleva solo parte de los pasos"
TRANSFER_EXISTS: Final = "ya existe un fichero de traslado con ese nombre y otro contenido"
WRITE_FAILED: Final = "no se pudo escribir en curated/"
INVALID_RECORD: Final = "una decisión exportada no se puede guardar"

OriginIndicio = Callable[[str, str, bool], str]

ClosureStatus = Literal["cerrada", "ensayo", "cola_abierta", "fallo"]


@dataclass(frozen=True)
class CloseTandaMunicipality:
    """Los recuentos de un municipio (sin ids)."""

    municipality_code: str
    direct: int  # decisiones de indicios directas
    roots: int  # decisiones de indicios raíz
    field_direct: int
    field_roots: int
    steps: int  # pasos de traslado del mapa
    no_transfer: tuple[tuple[str, int], ...]  # `sin_traslado` del mapa por motivo
    informative: tuple[tuple[str, int], ...]  # fuera_del_indice y huella_caducada
    other: int  # decisiones que no viajan ni son directas
    orphans: int  # decisiones de curated/ que no llegan a ningún tramo presente
    indicio_files: int  # `revisiones/<alias>.json` que cambian
    field_files: int  # `campo/<alias>.json` que cambian
    transfer_written: str | None  # ruta relativa del fichero de traslado nuevo


@dataclass(frozen=True)
class CloseTandaResult:
    status: ClosureStatus
    municipalities: tuple[CloseTandaMunicipality, ...] = ()
    queue: tuple[tuple[str, tuple[tuple[str, int], ...]], ...] = ()
    """Por municipio con la cola abierta, los recuentos de los motivos que bloquean (> 0)."""
    failures: tuple[tuple[str, str], ...] = ()
    """(municipio, motivo fijo)."""

    def ok(self) -> bool:
        return self.status in ("cerrada", "ensayo")


class _Failure(Exception):
    """Motivo fijo de fallo de un municipio."""


@dataclass(frozen=True)
class _Plan:
    summary: CloseTandaMunicipality
    indicio_files: tuple[IndicioReviewerFile, ...]
    field_files: tuple[FieldCheckReviewerFile, ...]
    transfer: ReviewTransferFile | None


def _checked_aliases(aliases: set[str], existing: set[str]) -> None:
    if len({github_user_key(a) for a in aliases}) != len(aliases):
        raise _Failure(ALIAS_CLASH)
    for alias in aliases:
        if any(
            github_user_key(name) == github_user_key(alias) and name != alias for name in existing
        ):
            raise _Failure(ALIAS_CLASH)


@dataclass(frozen=True)
class _Merged[F]:
    files: tuple[F, ...]
    changed: tuple[F, ...]
    aliases: frozenset[str]


class CloseTandaUseCase:
    def __init__(
        self,
        directory: BackofficeDeploymentDirectory,
        previous: TandaPreviousIndexSource,
        indicio_exports: IndicioExportSource,
        field_exports: FieldCheckExportSource,
        indicio_reviews: IndicioReviewSource,
        field_checks: FieldCheckSource,
        indicio_sink: IndicioReviewSink,
        field_sink: FieldCheckSink,
        transfer_sink: ReviewTransferSink,
    ) -> None:
        self._directory = directory
        self._previous = previous
        self._indicio_exports = indicio_exports
        self._field_exports = field_exports
        self._indicio_reviews = indicio_reviews
        self._field_checks = field_checks
        self._indicio_sink = indicio_sink
        self._field_sink = field_sink
        self._transfer_sink = transfer_sink

    def execute(
        self,
        batch_id: str,
        codes: Sequence[str],
        date: str,
        dry_run: bool,
        indicio_entries: Mapping[str, str],
        field_entries: Mapping[str, str],
    ) -> CloseTandaResult:
        """`codes`: los municipios de la tanda. `indicio_entries` y `field_entries`: por municipio,
        la etiqueta opaca de su exportación (con `raices_tanda=1`) para las fuentes."""
        failures: list[tuple[str, str]] = []
        exports: dict[str, tuple[IndicioBackofficeExport, FieldCheckExport]] = {}
        for code in codes:
            try:
                exports[code] = self._read_exports(
                    code, indicio_entries.get(code), field_entries.get(code)
                )
            except _Failure as error:
                failures.append((code, str(error)))
        queue: list[tuple[str, tuple[tuple[str, int], ...]]] = []
        for code, (indicios, _) in exports.items():
            counts = tanda_queue_open(self._summary(indicios))
            if queue_is_open(counts):
                queue.append((code, tuple((r, n) for r, n in counts if n > 0)))
        if queue:
            return CloseTandaResult("cola_abierta", queue=tuple(queue), failures=tuple(failures))
        plans: list[_Plan] = []
        if not failures:
            for code, (indicios, field) in exports.items():
                try:
                    plans.append(self._plan(batch_id, code, date, indicios, field))
                except _Failure as error:
                    failures.append((code, str(error)))
        if failures:
            return CloseTandaResult("fallo", failures=tuple(failures))
        municipalities = tuple(plan.summary for plan in plans)
        if dry_run:
            return CloseTandaResult("ensayo", municipalities)
        written: list[CloseTandaMunicipality] = []
        for plan in plans:
            try:
                written.append(self._write(plan))
            except _Failure as error:
                return CloseTandaResult(
                    "fallo",
                    tuple(written),
                    failures=((plan.summary.municipality_code, str(error)),),
                )
        return CloseTandaResult("cerrada", tuple(written))

    # --- Lectura -----------------------------------------------------------------------------

    def _read_exports(
        self, code: str, indicio_entry: str | None, field_entry: str | None
    ) -> tuple[IndicioBackofficeExport, FieldCheckExport]:
        if indicio_entry is None:
            raise _Failure(NO_INDICIO_EXPORT)
        if field_entry is None:
            raise _Failure(NO_FIELD_EXPORT)
        try:
            indicios = self._indicio_exports.read(indicio_entry)
        except (IndicioExportFileError, InvalidIndicioExportError) as error:
            raise _Failure(NO_INDICIO_EXPORT) from error
        try:
            field = self._field_exports.read(field_entry)
        except (FieldCheckExportFileError, InvalidFieldExportError) as error:
            raise _Failure(NO_FIELD_EXPORT) from error
        if indicios.municipality_code != code or field.municipality_code != code:
            raise _Failure(MUNICIPALITY_MISMATCH)
        return indicios, field

    @staticmethod
    def _summary(export: IndicioBackofficeExport) -> Mapping[str, object]:
        return {"no_exportados": dict(export.summary.not_exported)}

    # --- Plan de un municipio ----------------------------------------------------------------

    def _plan(
        self,
        batch_id: str,
        code: str,
        date: str,
        export: IndicioBackofficeExport,
        field: FieldCheckExport,
    ) -> _Plan:
        files = self._directory.read_review_indicio_packages(code)
        if files is None or files.index is None:
            raise _Failure(NO_PACKAGES)
        try:
            elements = package_transfer_elements(files.index, files.documents)
        except InvalidTandaTransferError as error:
            raise _Failure(NO_PACKAGES) from error
        targets = {e.element_id: (e.fingerprint, e.indicio or "") for e in elements}
        document = self._map_document(files, batch_id, code)
        try:
            previous = self._previous.indicios(code)
        except TandaPreviousIndexError as error:
            raise _Failure(BAD_PREVIOUS) from error
        empty: Mapping[str, object] = {"pares": []}
        map_document = document if document is not None else empty
        try:
            by_decision = classify_tanda_decisions(
                export.decisions,
                map_document,
                targets,
                lambda d: (d.tramo_id, d.tramo_sha256, d.decision == "rechazado"),
            )
            field_records = tuple(r for r in field.records if r.collection == "indicios")
            by_record = classify_tanda_decisions(
                field_records, map_document, targets, lambda r: (r.element_id, r.fingerprint, False)
            )
            roots = {d.tramo_id for d in by_decision.roots} | {
                r.element_id for r in by_record.roots
            }
            steps = (
                tanda_closure_steps(map_document, roots, previous, targets)
                if document is not None
                else ()
            )
        except InvalidTandaClosureError as error:
            raise _Failure(str(error)) from error
        try:
            existing = self._indicio_reviews.reviews(code)
            existing_checks = self._field_checks.checks(code)
        except (IndicioReviewFileError, FieldCheckFileError) as error:
            raise _Failure(BAD_CURATED) from error
        origin_indicio = self._origin_indicio(previous)
        reviews = self._indicio_merge(by_decision, targets, origin_indicio, existing.reviews)
        checks = self._field_merge(by_record, targets, origin_indicio, existing_checks.checks)
        transfers, transfer_file = self._transfers(code, date, document, steps, existing.transfers)
        final = tuple(r for r in existing.reviews if r.reviewed_by not in reviews.aliases) + tuple(
            r for file in reviews.files for r in file.reviews
        )
        final_checks = tuple(
            c for c in existing_checks.checks if c.checked_by not in checks.aliases
        ) + tuple(c for file in checks.files for c in file.checks)
        review_set = IndicioReviewSet(final, existing.roster, transfers, existing.no_transfers)
        orphans = self._validate(
            code, elements, review_set, FieldCheckSet(final_checks, transfers, ()), targets
        )
        self._check_modes(export, by_decision, review_set, targets)
        no_transfer = self._no_transfer_counts(document)
        informative = tuple((r, n) for r, n in tanda_queue_informative(self._summary(export)))
        other = (
            len(by_decision.other)
            + len(by_record.other)
            + (len(field.records) - len(field_records))
        )
        summary = CloseTandaMunicipality(
            municipality_code=code,
            direct=len(by_decision.direct),
            roots=len(by_decision.roots),
            field_direct=len(by_record.direct),
            field_roots=len(by_record.roots),
            steps=len(steps),
            no_transfer=no_transfer,
            informative=informative,
            other=other,
            orphans=orphans,
            indicio_files=len(reviews.changed),
            field_files=len(checks.changed),
            transfer_written=None,
        )
        return _Plan(summary, reviews.changed, checks.changed, transfer_file)

    @staticmethod
    def _map_document(
        files: MunicipalPackageFiles, batch_id: str, code: str
    ) -> Mapping[str, object] | None:
        if files.tanda_transfers_state == "ausente":
            return None
        document = files.tanda_transfers
        if (
            files.tanda_transfers_state != "legible"
            or document is None
            or files.index is None
            or tanda_transfer_problems(document)
            or tanda_transfer_index_problems(document, files.index)
            or document.get("municipio") != code
            or document.get("tanda") != batch_id
        ):
            raise _Failure(BAD_MAP)
        return document

    @staticmethod
    def _origin_indicio(previous: Mapping[tuple[str, str], str]) -> OriginIndicio:
        by_id: dict[str, set[str]] = {}
        for (tramo_id, _), indicio in previous.items():
            by_id.setdefault(tramo_id, set()).add(indicio)

        def find(tramo_id: str, fingerprint: str, rejected: bool) -> str:
            found = previous.get((tramo_id, fingerprint))
            if found is not None:
                return found
            # Un rechazo viaja con cualquier huella (ADR 0148 §3): su indicio es el único que
            # tuvo el id en los despliegues anteriores.
            candidates = by_id.get(tramo_id, set())
            if rejected and len(candidates) == 1:
                return next(iter(candidates))
            raise _Failure(UNKNOWN_ORIGIN)

        return find

    # --- Revisiones y campo ------------------------------------------------------------------

    @staticmethod
    def _indicio_merge(
        classified: TandaClassification[ExportedIndicioDecision],
        targets: Mapping[str, tuple[str, str]],
        origin_indicio: OriginIndicio,
        existing: Sequence[IndicioReview],
    ) -> _Merged[IndicioReviewerFile]:
        pairs = [(d, targets[d.tramo_id][1]) for d in classified.direct] + [
            (d, origin_indicio(d.tramo_id, d.tramo_sha256, d.decision == "rechazado"))
            for d in classified.roots
        ]
        by_alias: dict[str, list[IndicioReview]] = {}
        try:
            for decision, indicio in pairs:
                by_alias.setdefault(decision.reviewer, []).append(
                    to_indicio_review(decision, indicio)
                )
        except (InvalidIndicioExportError, InvalidIndicioReviewError) as error:
            raise _Failure(INVALID_RECORD) from error
        _checked_aliases(set(by_alias), {r.reviewed_by for r in existing})
        merged: list[IndicioReviewerFile] = []
        changed: list[IndicioReviewerFile] = []
        for alias in sorted(by_alias):
            current = [r for r in existing if r.reviewed_by == alias]
            try:
                result = merge_indicio_reviewer_file(alias, current, by_alias[alias])
            except InvalidIndicioExportError as error:
                raise _Failure(INVALID_RECORD) from error
            merged.append(result.file)
            if result.changed:
                changed.append(result.file)
        return _Merged(tuple(merged), tuple(changed), frozenset(by_alias))

    @staticmethod
    def _field_merge(
        classified: TandaClassification[ExportedFieldRecord],
        targets: Mapping[str, tuple[str, str]],
        origin_indicio: OriginIndicio,
        existing: Sequence[FieldCheck],
    ) -> _Merged[FieldCheckReviewerFile]:
        pairs = [(r, targets[r.element_id][1]) for r in classified.direct] + [
            (r, origin_indicio(r.element_id, r.fingerprint, False)) for r in classified.roots
        ]
        by_alias: dict[str, list[FieldCheck]] = {}
        try:
            for record, indicio in pairs:
                by_alias.setdefault(record.reviewer, []).append(to_field_check(record, indicio))
        except (InvalidFieldExportError, InvalidFieldCheckError) as error:
            raise _Failure(INVALID_RECORD) from error
        _checked_aliases(set(by_alias), {c.checked_by for c in existing})
        merged: list[FieldCheckReviewerFile] = []
        changed: list[FieldCheckReviewerFile] = []
        for alias in sorted(by_alias):
            current = [c for c in existing if c.checked_by == alias]
            try:
                result = merge_field_check_file(alias, current, by_alias[alias])
            except InvalidFieldExportError as error:
                raise _Failure(INVALID_RECORD) from error
            merged.append(result.file)
            if result.changed:
                changed.append(result.file)
        return _Merged(tuple(merged), tuple(changed), frozenset(by_alias))

    # --- Traslado ----------------------------------------------------------------------------

    def _transfers(
        self,
        code: str,
        date: str,
        document: Mapping[str, object] | None,
        steps: tuple[ReviewTransfer, ...],
        existing: tuple[ReviewTransfer, ...],
    ) -> tuple[tuple[ReviewTransfer, ...], ReviewTransferFile | None]:
        """Los traslados finales y el fichero nuevo. Si `curated/` ya lleva todos los pasos (una
        pasada anterior), no se escribe nada; si lleva solo parte, es un fallo."""
        if not steps or document is None:
            return existing, None
        new = tuple(step for step in steps if step not in existing)
        if not new:
            return existing, None
        if len(new) != len(steps):
            raise _Failure(PARTIAL_TRANSFER)
        try:
            file = closure_transfer_file(code, date, document, steps)
        except (InvalidTandaClosureError, InvalidReviewTransferError) as error:
            raise _Failure(BAD_MAP) from error
        if self._transfer_sink.exists(file):
            raise _Failure(TRANSFER_EXISTS)
        return existing + new, file

    @staticmethod
    def _no_transfer_counts(document: Mapping[str, object] | None) -> tuple[tuple[str, int], ...]:
        if document is None:
            return ()
        listed = document.get("sin_traslado")
        if not isinstance(listed, list):
            return ()
        counts = Counter(str(n.get("motivo")) for n in listed if isinstance(n, dict))
        return tuple(sorted(counts.items()))

    # --- Validación --------------------------------------------------------------------------

    @staticmethod
    def _validate(
        code: str,
        elements: Sequence[TransferElement],
        review_set: IndicioReviewSet,
        field_set: FieldCheckSet,
        targets: Mapping[str, tuple[str, str]],
    ) -> int:
        """`transfer_problem` con el índice desplegado como `present`, `reconcile_indicios` y
        `reconcile_field_checks` sobre sus tramos. Devuelve las revisiones huérfanas."""
        present = {e.element_id: e.indicio for e in elements}
        origins = {r.tramo_id for r in review_set.reviews} | {
            c.element_id for c in field_set.checks if c.collection == "indicios"
        }
        problem = transfer_problem(review_set.transfers, present, origins)
        if problem is not None:
            raise _Failure(BAD_TRANSFERS)
        items = tuple(
            index_reviewable(code, e.element_id, e.indicio or "", e.previous_ids) for e in elements
        )
        fingerprints = {tramo_id: sha for tramo_id, (sha, _) in targets.items()}
        try:
            state = reconcile_indicios(code, items, review_set, fingerprints)
            reconcile_field_checks(code, items, None, field_set)
        except (InvalidIndicioReviewError, InvalidFieldCheckError) as error:
            raise _Failure(BAD_FINAL) from error
        if state.stale_ids():
            raise _Failure(STALE_FINAL)
        return len(state.orphans)

    @staticmethod
    def _check_modes(
        export: IndicioBackofficeExport,
        classified: TandaClassification[ExportedIndicioDecision],
        review_set: IndicioReviewSet,
        targets: Mapping[str, tuple[str, str]],
    ) -> None:
        """CA4: la modalidad de cada destino, con las raíces que le llegan como `carried` (la
        tabla de `check_export_mode`; por persona gana la directa). Sin directas, la modalidad
        es la que el Worker puso en las raíces (la del destino)."""
        try:
            arrived = transferred_indicio_reviews(review_set)
        except InvalidIndicioReviewError as error:
            raise _Failure(BAD_FINAL) from error
        root_modes = {(d.tramo_id, github_user_key(d.reviewer)): d.mode for d in classified.roots}
        for target in sorted(set(arrived) | {d.tramo_id for d in classified.direct}):
            if target not in targets:
                continue  # destino intermedio de la cadena
            group = [d for d in classified.direct if d.tramo_id == target]
            copies = [
                (copy, root)
                for copy, root in arrived.get(target, ())
                if copy.indicio_sha256 == targets[target][0]
            ]
            modes = {
                root_modes[(root.tramo_id, github_user_key(root.reviewed_by))]
                for _, root in copies
                if (root.tramo_id, github_user_key(root.reviewed_by)) in root_modes
            }
            mode = group[0].mode if group else (next(iter(modes)) if len(modes) == 1 else None)
            if mode is None:
                if modes:
                    raise _Failure(MODE_MISMATCH)
                continue
            carried = [
                CarriedReviewView(
                    "aprobado" if copy.status == "approved" else "rechazado",
                    copy.reviewed_by,
                    copy.reviewed_at,
                    mode,
                )
                for copy, _ in copies
            ]
            try:
                if group:
                    check_export_mode(target, group, export.regime, noun="tramo", carried=carried)
                else:
                    check_export_mode(target, carried, export.regime, noun="tramo")
            except InvalidReviewImportError as error:
                raise _Failure(MODE_MISMATCH) from error

    # --- Escritura ---------------------------------------------------------------------------

    def _write(self, plan: _Plan) -> CloseTandaMunicipality:
        code = plan.summary.municipality_code
        try:
            if plan.indicio_files:
                self._indicio_sink.write_reviewer_files(code, plan.indicio_files)
            if plan.field_files:
                self._field_sink.write_reviewer_files(code, plan.field_files)
            path = self._transfer_sink.write(plan.transfer) if plan.transfer is not None else None
        except (IndicioReviewSinkError, FieldCheckSinkError, ReviewTransferFileError) as error:
            raise _Failure(WRITE_FAILED) from error
        return CloseTandaMunicipality(**{**plan.summary.__dict__, "transfer_written": path})


__all__ = ["CloseTandaMunicipality", "CloseTandaResult", "CloseTandaUseCase"]

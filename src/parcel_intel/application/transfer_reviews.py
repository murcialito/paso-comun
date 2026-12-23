"""Caso de uso `trasladar-revisiones` — historia #847, ADR 0148.

Por municipio y colección (indicios, candidatos): cruza los elementos **anteriores** (para los
indicios, lo publicado más lo retirado por revisión: la colección revisable de #870) con sus
revisiones y comprobaciones de campo, se queda con los que tienen alguna **vigente** y cuyo id ya
no existe en los elementos **nuevos**, aplica la regla de correspondencia del dominio
(`match_elements`) y escribe una pasada de traslado (`traslado_revision@1`) con el sink.

Las revisiones no se tocan: solo se escribe el fichero de traslado. Sin red, LLM ni base de
datos. Los motivos de fallo de un municipio no llevan valores de los ficheros.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from parcel_intel.domain.candidate_review import (
    InvalidCandidateReviewError,
    candidate_fingerprint,
    reconcile,
)
from parcel_intel.domain.cut_candidate import CutCandidate, MunicipalCutCandidateReport
from parcel_intel.domain.field_check import (
    FieldCheckState,
    InvalidFieldCheckError,
    reconcile_field_checks,
)
from parcel_intel.domain.indicio_package import (
    InvalidIndicioError,
    ReviewableIndicio,
    reviewable_indicios,
)
from parcel_intel.domain.indicio_review import InvalidIndicioReviewError, reconcile_indicios
from parcel_intel.domain.review_transfer import (
    NO_TRANSFER_REASONS,
    TRANSFER_MIN_OVERLAP,
    CrossingFootprint,
    InvalidReviewTransferError,
    NoTransfer,
    ReviewTransferFile,
    TransferCollection,
    TransferElement,
    match_elements,
)
from parcel_intel.domain.review_transfer_elements import candidate_element, indicio_element
from parcel_intel.ports.candidate_review_source import CandidateReviewSource
from parcel_intel.ports.cut_candidate_source import CutCandidateSource
from parcel_intel.ports.discrepancy_report_source import DiscrepancyReportSource
from parcel_intel.ports.errors import (
    CandidateReviewFileError,
    CutCandidateFileError,
    DiscrepancyReportUnavailableError,
    FieldCheckFileError,
    IndicioReviewFileError,
    InfrastructureCrossingFileError,
    PublishedIndicioFileError,
    ReviewTransferFileError,
)
from parcel_intel.ports.field_check_source import FieldCheckSource
from parcel_intel.ports.indicio_review_source import IndicioReviewSource
from parcel_intel.ports.infrastructure_crossing_store import InfrastructureCrossingSource
from parcel_intel.ports.published_indicio_source import PublishedIndicioSource
from parcel_intel.ports.review_transfer_sink import ReviewTransferSink

TransferOutcome = Literal["trasladado", "sin_cambios", "fallo"]

NO_CROSSINGS_FILE = (
    "no hay fichero de cruces con infraestructura del municipio: los tramos retirados por un "
    "cruce no llevan el motivo retirado_por_cruce (ejecuta publicar-discrepancias)"
)
NO_DISCREPANCY_REPORT = (
    "trasladar-revisiones: no hay informe de discrepancias nuevo del municipio; regenéralo con "
    "`discrepancias` (historia #845)"
)


@dataclass(frozen=True)
class CollectionTransferSummary:
    """Recuento de una colección de un municipio, sin identificadores (CA8)."""

    collection: TransferCollection
    transferred: int
    by_reason: tuple[tuple[str, int], ...]  # (motivo, n) en el orden de NO_TRANSFER_REASONS

    @property
    def not_transferred(self) -> int:
        return sum(n for _, n in self.by_reason)


@dataclass(frozen=True)
class MunicipalTransferResult:
    municipality_code: str
    outcome: TransferOutcome
    files: tuple[ReviewTransferFile, ...] = ()
    written: tuple[str, ...] = ()
    error: str | None = None
    notes: tuple[str, ...] = ()
    """Avisos del municipio sin valores de ficheros (p. ej. falta el fichero de cruces)."""

    def summaries(self) -> tuple[CollectionTransferSummary, ...]:
        return tuple(_summary(f) for f in self.files)


def _summary(file: ReviewTransferFile) -> CollectionTransferSummary:
    counts: Counter[str] = Counter(n.reason for n in file.no_transfers)
    return CollectionTransferSummary(
        file.collection,
        len(file.transfers),
        tuple((reason, counts[reason]) for reason in NO_TRANSFER_REASONS if counts[reason]),
    )


class _Failed(Exception):
    pass


def _criterion(items: Sequence[ReviewableIndicio]) -> str:
    found = sorted({item.criterion for item in items})
    return " + ".join(found) if found else "sin_criterio"


class TransferReviews:
    def __init__(
        self,
        *,
        old_indicios: PublishedIndicioSource,
        new_indicios: PublishedIndicioSource,
        old_candidates: CutCandidateSource | None,
        new_candidates: CutCandidateSource | None,
        indicio_reviews: IndicioReviewSource,
        candidate_reviews: CandidateReviewSource,
        field_checks: FieldCheckSource,
        sink: ReviewTransferSink,
        date: str,
        commit: str | None = None,
        previous_candidates: str | None = None,
        discrepancies: DiscrepancyReportSource | None = None,
        crossings: InfrastructureCrossingSource | None = None,
    ) -> None:
        self._old_indicios = old_indicios
        self._new_indicios = new_indicios
        self._old_candidates = old_candidates
        self._new_candidates = new_candidates
        self._indicio_reviews = indicio_reviews
        self._candidate_reviews = candidate_reviews
        self._field_checks = field_checks
        self._sink = sink
        self._date = date
        self._commit = commit
        self._previous_candidates = previous_candidates
        self._discrepancies = discrepancies
        self._crossings = crossings
        self._notes: list[str] = []

    def execute(self, codes: Sequence[str]) -> tuple[MunicipalTransferResult, ...]:
        return tuple(self._one(code) for code in codes)

    def _one(self, code: str) -> MunicipalTransferResult:
        self._notes = []
        try:
            files = self._files(code)
        except _Failed as error:
            return MunicipalTransferResult(code, "fallo", error=str(error))
        notes = tuple(self._notes)
        if not files:
            return MunicipalTransferResult(code, "sin_cambios", notes=notes)
        try:
            written = tuple(self._sink.write(f) for f in files)
        except ReviewTransferFileError as error:
            return MunicipalTransferResult(code, "fallo", files, error=error.detail, notes=notes)
        return MunicipalTransferResult(code, "trasladado", files, written, notes=notes)

    def _files(self, code: str) -> tuple[ReviewTransferFile, ...]:
        try:
            old_file = self._old_indicios.read(code)
            new_file = self._new_indicios.read(code)
            old_items = reviewable_indicios(old_file) if old_file is not None else ()
            new_items = reviewable_indicios(new_file) if new_file is not None else ()
            old_report = self._report(self._old_candidates, code)
            new_report = self._report(self._new_candidates, code)
            checks = self._field_checks.checks(code)
            old_candidates = old_report.candidates if old_report is not None else None
            field = reconcile_field_checks(code, old_items, old_candidates, checks)
            files: list[ReviewTransferFile] = []
            if old_file is not None and new_file is not None:
                road_covered = self._road_covered(code)
                footprints = self._footprints(code, new_file.retired_by_review, new_items)
                found = self._indicios(code, old_items, new_items, field, road_covered, footprints)
                if found is not None:
                    files.append(found)
            if old_report is not None and new_report is not None:
                found = self._candidates(code, old_report, new_report, field)
                if found is not None:
                    files.append(found)
            return tuple(files)
        except (
            IndicioReviewFileError,
            CandidateReviewFileError,
            FieldCheckFileError,
            CutCandidateFileError,
        ) as error:
            raise _Failed(error.detail) from error
        except InfrastructureCrossingFileError as error:
            raise _Failed(error.reason) from error
        except (
            PublishedIndicioFileError,
            InvalidIndicioError,
            InvalidIndicioReviewError,
            InvalidCandidateReviewError,
            InvalidFieldCheckError,
            InvalidReviewTransferError,
        ) as error:
            raise _Failed(str(error)) from error

    def _footprints(
        self, code: str, retired: frozenset[str], new_items: Sequence[ReviewableIndicio]
    ) -> tuple[CrossingFootprint, ...]:
        """Huellas de los cruces del fichero interno `cruces_infraestructura@2` (ADR 0150 §6).
        `indicio_published`: sale alguna feature del indicio nuevo (o la absorbe una unión). Sin
        fuente no hay huellas; sin fichero del municipio tampoco, y se avisa en el resumen."""
        if self._crossings is None:
            return ()
        stored = self._crossings.read(code)
        if stored is None:
            self._notes.append(NO_CROSSINGS_FILE)
            return ()
        published: set[str] = set()
        for item in new_items:
            if item.tramo_id not in retired:
                published.add(item.indicio)
                published.update(origin.indicio_id for origin in item.origins)
        return tuple(
            CrossingFootprint(
                c.indicio_id,
                c.previous_ids,
                c.route_id,
                c.km,
                c.indicio_id in published,
            )
            for c in stored.crossings
        )

    def _road_covered(self, code: str) -> frozenset[str]:
        """Ids anteriores que la red asfaltada del IGN cubre (`ids_anteriores_cubiertos_por_
        red_ign` del informe nuevo, ADR 0151). Sin fuente, ninguno. Sin informe, el municipio falla
        con un mensaje fijo; un informe ilegible o de otro criterio se propaga."""
        if self._discrepancies is None:
            return frozenset()
        try:
            report = self._discrepancies.get_report(code)
        except DiscrepancyReportUnavailableError as error:
            raise _Failed(NO_DISCREPANCY_REPORT) from error
        change = report.criterion_change
        return frozenset(change.road_covered_previous_ids) if change is not None else frozenset()

    @staticmethod
    def _report(source: CutCandidateSource | None, code: str) -> MunicipalCutCandidateReport | None:
        return source.get_report(code) if source is not None else None

    def _indicios(
        self,
        code: str,
        old_items: Sequence[ReviewableIndicio],
        new_items: Sequence[ReviewableIndicio],
        field: FieldCheckState,
        road_covered: frozenset[str] = frozenset(),
        footprints: tuple[CrossingFootprint, ...] = (),
    ) -> ReviewTransferFile | None:
        state = reconcile_indicios(code, old_items, self._indicio_reviews.reviews(code))
        vigent: set[str] = set()
        with_data: set[str] = set()
        inherited_only: set[str] = set()
        for reviewed in state.indicios:
            if reviewed.reviews:
                with_data.add(reviewed.tramo_id)
            current = [
                r
                for r in reviewed.reviews
                if r.status == "rejected" or r.indicio_sha256 == reviewed.fingerprint
            ]
            # Solo viaja lo que cuelga del propio tramo (directa o ya trasladada): los rechazos
            # heredados de los orígenes de una feature unida (#759) no (ADR 0148, Consecuencias).
            own = [r for r in current if not any(r is i for i in reviewed.inherited)]
            if own:
                vigent.add(reviewed.tramo_id)
            elif current:
                inherited_only.add(reviewed.tramo_id)
        with_data.update(o.review.tramo_id for o in state.orphans)
        self._field_data("indicios", field, vigent, with_data)
        inherited_only -= vigent
        return self._file(
            code,
            "indicios",
            [indicio_element(i) for i in old_items],
            [indicio_element(i) for i in new_items],
            vigent,
            with_data,
            _criterion(old_items),
            _criterion(new_items),
            union_only=inherited_only,
            road_covered=road_covered,
            footprints=footprints,
        )

    def _candidates(
        self,
        code: str,
        old_report: MunicipalCutCandidateReport,
        new_report: MunicipalCutCandidateReport,
        field: FieldCheckState,
    ) -> ReviewTransferFile | None:
        state = reconcile(old_report, self._candidate_reviews.reviews(code))
        vigent: set[str] = set()
        with_data: set[str] = set()
        for reviewed in state.candidates:
            decisive = [r for r in reviewed.reviews if r.status != "proposed"]
            if decisive:
                with_data.add(reviewed.candidate.candidate_id)
            if any(
                r.status == "rejected" or r.candidate_sha256 == reviewed.fingerprint
                for r in decisive
            ):
                vigent.add(reviewed.candidate.candidate_id)
        with_data.update(r.candidate_id for r in state.orphans if r.status != "proposed")
        self._field_data("candidatos", field, vigent, with_data)
        return self._file(
            code,
            "candidatos",
            [_candidate(c) for c in old_report.candidates],
            [_candidate(c) for c in new_report.candidates],
            vigent,
            with_data,
            old_report.discrepancy_criterion_id,
            new_report.discrepancy_criterion_id,
            same_id_transfer=True,
        )

    @staticmethod
    def _field_data(
        collection: TransferCollection,
        field: FieldCheckState,
        vigent: set[str],
        with_data: set[str],
    ) -> None:
        for element in field.elements:
            if element.collection != collection:
                continue
            with_data.add(element.element_id)
            if element.current():
                vigent.add(element.element_id)
        with_data.update(
            o.check.element_id for o in field.orphans if o.check.collection == collection
        )

    def _file(
        self,
        code: str,
        collection: TransferCollection,
        old_elements: Sequence[TransferElement],
        new_elements: Sequence[TransferElement],
        vigent: set[str],
        with_data: set[str],
        origin_criterion: str,
        target_criterion: str,
        union_only: set[str] | None = None,
        road_covered: frozenset[str] = frozenset(),
        footprints: tuple[CrossingFootprint, ...] = (),
        same_id_transfer: bool = False,
    ) -> ReviewTransferFile | None:
        new_ids = {e.element_id for e in new_elements}
        # Feature unida con solo rechazos heredados de sus orígenes: no se traslada y se lista
        # como `ambiguo_varios_origenes` (diseño de #847 §1, features unidas).
        union = (union_only or set()) - new_ids
        # Un elemento cuyo id y huella no cambian no necesita traslado (CA5). En candidatos, el
        # que conserva el id con otra huella sí se traslada 1→1 (ADR 0148 §4, 2026-12-23).
        reviewed = vigent - new_ids
        if same_id_transfer:
            old_fp = {e.element_id: e.fingerprint for e in old_elements}
            new_fp = {e.element_id: e.fingerprint for e in new_elements}
            reviewed |= {i for i in vigent & new_ids if i in old_fp and old_fp[i] != new_fp[i]}
        transfers, no_transfers = match_elements(
            collection, old_elements, new_elements, reviewed, road_covered, footprints
        )
        stale = tuple(
            NoTransfer(collection, element_id, "no_vigente")
            for element_id in sorted(with_data - vigent - new_ids - union)
        )
        unions = tuple(
            NoTransfer(collection, element_id, "ambiguo_varios_origenes")
            for element_id in sorted(union)
        )
        listed = tuple(sorted(no_transfers + stale + unions, key=lambda n: n.origin_id))
        if not transfers and not listed:
            return None
        return ReviewTransferFile(
            collection=collection,
            municipality_code=code,
            date=self._date,
            origin_criterion=origin_criterion,
            target_criterion=target_criterion,
            threshold=TRANSFER_MIN_OVERLAP,
            commit=self._commit,
            previous_candidates=self._previous_candidates if collection == "candidatos" else None,
            transfers=transfers,
            no_transfers=listed,
        )


def _candidate(candidate: CutCandidate) -> TransferElement:
    return candidate_element(candidate, candidate_fingerprint(candidate))


__all__ = [
    "CollectionTransferSummary",
    "MunicipalTransferResult",
    "TransferReviews",
]

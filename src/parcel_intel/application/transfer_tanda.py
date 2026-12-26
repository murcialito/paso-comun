"""Caso de uso `trasladar-tanda` — historia #1043, hija A de #1037 (ADR 0175).

Por municipio de una tanda en `revision`: compara los paquetes de indicios **desplegados** (lado
anterior) con los recién generados por `revision-tanda` (lado nuevo), aplica la regla de
correspondencia del ADR 0148 (`match_elements`) y escribe el mapa `traslados_tanda@1` junto a los
paquetes nuevos. No lee decisiones (están en R2): todo tramo anterior cuyo (id, huella) cambia
cuenta como revisado, así que un n→1 sale siempre `ambiguo_varios_origenes` (opción conservadora
del ADR 0148). Sin red ni LLM. Los motivos de fallo son fijos y no llevan valores de ficheros.
"""

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

from parcel_intel.domain.review_transfer import (
    NO_TRANSFER_REASONS,
    CrossingFootprint,
    InvalidReviewTransferError,
    NoTransfer,
    ReviewTransfer,
    TransferElement,
    match_elements,
)
from parcel_intel.domain.tanda_transfer import (
    InvalidTandaTransferError,
    build_tanda_transfer_document,
    compose_tanda_transfers_counted,
    package_criterion,
    package_transfer_elements,
    tanda_transfer_document,
    tanda_transfer_index_problems,
    tanda_transfer_problems,
)
from parcel_intel.ports.backoffice_deployment import MunicipalPackageFiles
from parcel_intel.ports.discrepancy_report_source import DiscrepancyReportSource
from parcel_intel.ports.errors import (
    DiscrepancyReportUnavailableError,
    InfrastructureCrossingFileError,
    TandaTransferFileError,
)
from parcel_intel.ports.infrastructure_crossing_store import InfrastructureCrossingSource
from parcel_intel.ports.tanda_transfer import TandaTransferSink

TandaTransferStatus = Literal["trasladado", "sin_cambios", "sin_anterior", "fallo"]

STALE_MAP = (
    "sin cambios, pero el directorio nuevo ya lleva un traslados_tanda.json de una ejecución "
    "anterior: bórralo, el armado lo rechazaría"
)
PREVIOUS_MAP_INVALID = (
    "el mapa de traslados de los paquetes desplegados no pasa la barrera; no se escribe"
)
DROPPED_ORIGINS = (
    "{n} referencias de origen con el mismo id y otra huella se han descartado al encadenar: "
    "una aprobación hecha sobre la huella descartada ya no viaja (los rechazos sí); hay que "
    "volver a aprobarla"
)
NO_CURRENT_PACKAGES = (
    "el municipio no tiene paquetes nuevos; ejecuta revision-tanda con el criterio nuevo"
)
UNREADABLE_PACKAGES = "los paquetes de un lado no tienen un índice legible"
NO_DISCREPANCY_REPORT = (
    "no hay informe de discrepancias nuevo del municipio; regenéralo con `discrepancias`"
)
NO_CROSSINGS_FILE = (
    "no hay fichero de cruces con infraestructura del municipio: los tramos retirados por un "
    "cruce no llevan el motivo retirado_por_cruce"
)
INVALID_DOCUMENT = "el mapa de traslados no pasa la barrera; no se escribe"


@dataclass(frozen=True)
class TandaTransferOutcome:
    municipality_code: str
    outcome: TandaTransferStatus
    pairs: int = 0
    not_transferred: Mapping[str, int] = field(default_factory=dict)
    """Motivo -> recuento, en el orden de `NO_TRANSFER_REASONS`. Sin ids."""
    error: str | None = None
    """Motivo fijo, sin valores."""
    notes: tuple[str, ...] = ()
    written: str | None = None
    """Ruta relativa escrita; `None` con `--ensayo` o sin traslado."""


class _Failed(Exception):
    pass


class TransferTandaReviewsUseCase:
    def __init__(
        self,
        *,
        previous: Callable[[str], MunicipalPackageFiles | None],
        current: Callable[[str], MunicipalPackageFiles | None],
        sink: TandaTransferSink | None,
        crossings: InfrastructureCrossingSource | None = None,
        discrepancies: DiscrepancyReportSource | None = None,
    ) -> None:
        self._previous = previous
        self._current = current
        self._sink = sink
        self._crossings = crossings
        self._discrepancies = discrepancies

    def execute(self, batch_id: str, codes: Sequence[str]) -> tuple[TandaTransferOutcome, ...]:
        return tuple(self._one(batch_id, code) for code in codes)

    def _one(self, batch_id: str, code: str) -> TandaTransferOutcome:
        notes: list[str] = []
        try:
            return self._transfer(batch_id, code, notes)
        except _Failed as error:
            return TandaTransferOutcome(code, "fallo", error=str(error), notes=tuple(notes))
        except (InvalidTandaTransferError, InvalidReviewTransferError) as error:
            return TandaTransferOutcome(code, "fallo", error=str(error), notes=tuple(notes))
        except TandaTransferFileError as error:
            return TandaTransferOutcome(code, "fallo", error=error.detail, notes=tuple(notes))

    def _transfer(self, batch_id: str, code: str, notes: list[str]) -> TandaTransferOutcome:
        previous = self._previous(code)
        if previous is None:
            return TandaTransferOutcome(code, "sin_anterior")
        current = self._current(code)
        if current is None:
            raise _Failed(NO_CURRENT_PACKAGES)
        if previous.index is None or current.index is None:
            raise _Failed(UNREADABLE_PACKAGES)
        previous_map = self._previous_map(previous)
        old = package_transfer_elements(previous.index, previous.documents)
        new = package_transfer_elements(current.index, current.documents)
        unchanged = {(e.element_id, e.fingerprint) for e in new}
        reviewed = {e.element_id for e in old if (e.element_id, e.fingerprint) not in unchanged}
        if not reviewed and previous_map is None:
            stale = current.tanda_transfers_state != "ausente"
            return TandaTransferOutcome(code, "sin_cambios", notes=(STALE_MAP,) if stale else ())
        transfers: Sequence[ReviewTransfer] = ()
        no_transfers: Sequence[NoTransfer] = ()
        if reviewed:
            transfers, no_transfers = match_elements(
                "indicios",
                old,
                new,
                reviewed,
                self._road_covered(code),
                self._footprints(code, new, notes),
            )
        origin_criterion = package_criterion(previous.documents)
        target_criterion = package_criterion(current.documents)
        if previous_map is None:
            document = tanda_transfer_document(
                code, batch_id, origin_criterion, target_criterion, transfers, no_transfers
            )
        else:
            kept_ids = {e.element_id for e in old if (e.element_id, e.fingerprint) in unchanged}
            composed, listed, dropped = compose_tanda_transfers_counted(
                previous_map, transfers, no_transfers, kept_ids
            )
            if dropped:
                notes.append(DROPPED_ORIGINS.format(n=dropped))
            document = build_tanda_transfer_document(
                code, batch_id, origin_criterion, target_criterion, composed, listed
            )
        if tanda_transfer_problems(document) or tanda_transfer_index_problems(
            document, current.index
        ):
            raise _Failed(INVALID_DOCUMENT)
        pairs = document["pares"]
        unmatched = document["sin_traslado"]
        assert isinstance(pairs, list) and isinstance(unmatched, list)
        counts: Counter[str] = Counter(str(n["motivo"]) for n in unmatched)
        by_reason = {r: counts[r] for r in NO_TRANSFER_REASONS if counts[r]}
        written = self._sink.write(code, document) if self._sink is not None else None
        return TandaTransferOutcome(
            code,
            "trasladado",
            pairs=len(pairs),
            not_transferred=by_reason,
            notes=tuple(notes),
            written=written,
        )

    def _previous_map(self, previous: MunicipalPackageFiles) -> Mapping[str, object] | None:
        """El mapa que ya llevan los paquetes desplegados, validado contra su índice (la
        barrera de A contra el índice anterior). Sin mapa, `None`; ilegible o inválido, el
        municipio falla."""
        if previous.tanda_transfers_state == "ausente":
            return None
        document = previous.tanda_transfers
        if (
            previous.tanda_transfers_state != "legible"
            or document is None
            or previous.index is None
            or tanda_transfer_problems(document)
            or tanda_transfer_index_problems(document, previous.index)
        ):
            raise _Failed(PREVIOUS_MAP_INVALID)
        return document

    def _road_covered(self, code: str) -> frozenset[str]:
        """Ids anteriores que la red asfaltada del IGN cubre (ADR 0151). Sin fuente, ninguno;
        con fuente y sin informe, el municipio falla."""
        if self._discrepancies is None:
            return frozenset()
        try:
            report = self._discrepancies.get_report(code)
        except DiscrepancyReportUnavailableError as error:
            raise _Failed(NO_DISCREPANCY_REPORT) from error
        change = report.criterion_change
        return frozenset(change.road_covered_previous_ids) if change is not None else frozenset()

    def _footprints(
        self, code: str, new: Sequence[TransferElement], notes: list[str]
    ) -> tuple[CrossingFootprint, ...]:
        """Huellas de los cruces del fichero interno `cruces_infraestructura@2` (ADR 0150 §6).
        `indicio_published`: el indicio sale en algún tramo de los paquetes nuevos. Sin fuente no
        hay huellas; sin fichero del municipio tampoco, y se avisa."""
        if self._crossings is None:
            return ()
        try:
            stored = self._crossings.read(code)
        except InfrastructureCrossingFileError as error:
            raise _Failed(error.reason) from error
        if stored is None:
            notes.append(NO_CROSSINGS_FILE)
            return ()
        published = {e.indicio for e in new if e.indicio is not None}
        return tuple(
            CrossingFootprint(
                c.indicio_id, c.previous_ids, c.route_id, c.km, c.indicio_id in published
            )
            for c in stored.crossings
        )


__all__ = ["TandaTransferOutcome", "TransferTandaReviewsUseCase"]

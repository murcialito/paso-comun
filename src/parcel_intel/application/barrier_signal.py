"""Señal interna `barrera_osm` por candidato a corte (historia #644, ADR 0121).

Lee el informe de candidatos (#128), el informe INTERNO de discrepancias (la semianchura del
sujeto) y las descargas de barreras de OSM (solo caché: el adapter se construye sin red), y
escribe un informe INTERNO aparte. No toca el fichero de candidatos, `confidence` ni la huella de
revisión, y no crea candidatos. Sin LLM ni red."""

from collections.abc import Mapping

from parcel_intel.domain.barrier_signal import (
    BARRIER_SIGNAL_METHOD,
    BarrierIndex,
    BarrierReading,
    MunicipalBarrierReport,
    no_data_reading,
    read_barriers,
    strip_half_width,
)
from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.discrepancy_report import MunicipalDiscrepancyReport
from parcel_intel.domain.geometry import bbox_with_margin
from parcel_intel.domain.physical_barrier import BARRIER_KINDS, BarrierDownload, BarrierKind
from parcel_intel.domain.provenance import Provenance
from parcel_intel.ports.barrier_signal_sink import BarrierSignalSink
from parcel_intel.ports.cut_candidate_source import CutCandidateSource
from parcel_intel.ports.discrepancy_report_source import DiscrepancyReportSource
from parcel_intel.ports.errors import (
    DiscrepancyReportUnavailableError,
    MunicipalBoundaryNotFoundError,
    MunicipalBoundaryUnusableError,
)
from parcel_intel.ports.municipal_boundary import MunicipalBoundaryPort
from parcel_intel.ports.physical_barrier import BarrierDataUnavailableError, PhysicalBarrierPort

_CACHE_MISS_PREFIX = "sin caché"


def _missing_reason(kind: BarrierKind, reason: str) -> str:
    if reason.startswith(_CACHE_MISS_PREFIX):
        return f"sin caché de OSM de {kind}; ejecuta osm-barreras-municipios en local"
    return f"sin datos de OSM de {kind}: {reason}"


def _half_widths(report: MunicipalDiscrepancyReport) -> dict[str, float | None]:
    """Semianchura del sujeto por `record_id` (None si el registro no trae la geometría)."""
    widths: dict[str, float | None] = {}
    for record in report.records:
        shape = record.trails[0].geometry if record.trails else None
        widths[record.record_id] = None if shape is None else strip_half_width(shape)
    return widths


class ComputeBarrierSignalUseCase:
    """Sin fichero de candidatos devuelve `None` («sin candidatos»): no escribe y no es fallo.
    Sin caché de algún tipo, sin límite o sin informe de discrepancias, los candidatos salen
    `sin_datos` con su motivo (nunca «sin barrera») y el informe se escribe igual. Un fichero
    roto se propaga: no es «sin datos» (ADR 0030 §3)."""

    def __init__(
        self,
        candidates: CutCandidateSource,
        discrepancies: DiscrepancyReportSource,
        boundaries: MunicipalBoundaryPort,
        barriers: PhysicalBarrierPort,
        sink: BarrierSignalSink,
    ) -> None:
        self._candidates = candidates
        self._discrepancies = discrepancies
        self._boundaries = boundaries
        self._barriers = barriers
        self._sink = sink

    def execute(self, municipality_code: str) -> MunicipalBarrierReport | None:
        report = self._candidates.get_report(municipality_code)
        if report is None:
            return None
        if report.municipality_code != municipality_code:
            raise ValueError("el informe de candidatos es de otro municipio")
        candidates = report.candidates  # orden del fichero de candidatos

        widths: dict[str, float | None] | None
        try:
            widths = _half_widths(self._discrepancies.get_report(municipality_code))
        except DiscrepancyReportUnavailableError:
            widths = None

        downloads: dict[BarrierKind, BarrierDownload] = {}
        reason: str | None = None
        try:
            boundary = self._boundaries.get_municipal_boundaries([municipality_code])[0]
        except (MunicipalBoundaryNotFoundError, MunicipalBoundaryUnusableError) as error:
            reason = f"sin límite municipal: {error}"
        else:
            bbox = bbox_with_margin(boundary.geometry, 0.0)
            for kind in BARRIER_KINDS:
                try:
                    downloads[kind] = self._barriers.get_barriers_in_bbox(bbox, kind)
                except BarrierDataUnavailableError as error:
                    reason = reason or _missing_reason(kind, error.reason)

        if reason is not None:
            readings = tuple(no_data_reading(c, reason) for c in candidates)
            provenance: tuple[Provenance, ...] = ()
        else:
            readings = self._read_all(candidates, widths, downloads)
            provenance = tuple(downloads[kind].provenance for kind in BARRIER_KINDS)
        result = MunicipalBarrierReport(
            municipality_code=municipality_code,
            method=BARRIER_SIGNAL_METHOD,
            readings=readings,
            provenance=provenance,
        )
        self._sink.write(result)
        return result

    @staticmethod
    def _read_all(
        candidates: tuple[CutCandidate, ...],
        widths: Mapping[str, float | None] | None,
        downloads: Mapping[BarrierKind, BarrierDownload],
    ) -> tuple[BarrierReading, ...]:
        index = BarrierIndex(downloads)
        readings: list[BarrierReading] = []
        for candidate in candidates:
            if widths is None:
                readings.append(no_data_reading(candidate, "sin informe interno de discrepancias"))
                continue
            half_width = widths.get(candidate.discrepancy_ids[0])
            if half_width is None:
                readings.append(
                    no_data_reading(
                        candidate, "el registro de discrepancia base no está en el informe interno"
                    )
                )
                continue
            readings.append(read_barriers(candidate, half_width, downloads, index))
        return tuple(readings)

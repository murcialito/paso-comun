"""Serie completa de vuelos de los indicios publicables de un municipio: manifiesto v3 --
historia #860, ADR 0152.

Los mismos tramos que `imagenes-comparacion-indicios` (id `record_id`, trazo `image_axis`,
leídos del informe INTERNO de discrepancias), con la serie completa de
`BuildComparisonSeriesUseCase`."""

from parcel_intel.application.build_comparison_series import BuildComparisonSeriesUseCase
from parcel_intel.application.build_indicio_comparisons import indicio_stretch_requests
from parcel_intel.domain.comparison_series import SeriesManifest
from parcel_intel.ports.discrepancy_report_source import DiscrepancyReportSource


class BuildIndicioComparisonSeriesUseCase:
    def __init__(
        self, reports: DiscrepancyReportSource, series: BuildComparisonSeriesUseCase
    ) -> None:
        self._reports = reports
        self._series = series

    def execute(self, municipality_code: str) -> SeriesManifest:
        """Propaga `InternalReportRequiredError`, `DiscrepancyReportUnavailableError`,
        `MunicipalWindowLimitError`, `SeriesRequestLimitError`, `SeriesFailuresError`, etc."""
        report = self._reports.get_report(municipality_code)
        return self._series.execute(
            municipality_code, indicio_stretch_requests(report, municipality_code)
        )

"""Caso de uso: resumen interno de una tanda del ámbito (historia #965, ADR 0166).

Lee, sin red ni LLM, lo que la tubería interna dejó de cada municipio de la tanda y dice qué
fuentes la cubren y cuánta revisión pide. Un canal ausente o ilegible es `no_legible`, nunca
`no_cubre`; un fichero ausente es `None`, nunca 0. Un fichero ilegible es un fallo del
municipio (lección de #128): se anota en `BatchSummary.failures` y se sigue con el resto. Por
eso los lectores se capturan con `Exception`: los errores de formato de cada adapter no son
de `ports` y ninguno debe convertirse en «sin dato»."""

from collections.abc import Callable
from datetime import date

from parcel_intel.domain.batch_summary import (
    BatchSummary,
    MunicipalityLoad,
    SourceCheck,
)
from parcel_intel.domain.comparison_series import SeriesManifest
from parcel_intel.domain.published_discrepancy import published_indicio_ids
from parcel_intel.domain.scope import batch_codes, scope_municipality
from parcel_intel.domain.sentinel_ndvi_signal import Campaign
from parcel_intel.ports.comparison_series import ComparisonSeriesSource
from parcel_intel.ports.cut_candidate_source import CutCandidateSource
from parcel_intel.ports.discrepancy_report_source import DiscrepancyReportSource
from parcel_intel.ports.errors import DiscrepancyReportUnavailableError, TrailLayerUnavailableError
from parcel_intel.ports.indicio_stretch_source import IndicioStretchSource
from parcel_intel.ports.livestock_trail_pieces import LivestockTrailPiecesPort
from parcel_intel.ports.sentinel_ndvi import SentinelNdviScenesPort, SentinelNdviUnavailableError

IDEM_SOURCE = "idem_vias_pecuarias"
UNREADABLE = "fichero ilegible"

LayerDate = Callable[[str], date | None]
"""Fecha de la capa derivada de vías pecuarias de un INE (la de su fichero); `None` sin fichero."""


def _plural(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def _base_url(url: str) -> str:
    return url.split("?", 1)[0]


class SummarizeBatchUseCase:
    def __init__(
        self,
        *,
        pieces: LivestockTrailPiecesPort,
        series: ComparisonSeriesSource,
        scenes: SentinelNdviScenesPort,
        internal_reports: DiscrepancyReportSource,
        publishable_reports: DiscrepancyReportSource,
        stretches: IndicioStretchSource,
        candidates: CutCandidateSource,
        idem_url: str,
        layer_date: LayerDate,
    ) -> None:
        self._pieces = pieces
        self._series = series
        self._scenes = scenes
        self._internal = internal_reports
        self._publishable = publishable_reports
        self._stretches = stretches
        self._candidates = candidates
        self._idem_url = idem_url
        self._layer_date = layer_date

    def execute(
        self,
        batch_id: str,
        campaign_year: int,
        minutes_per_stretch: float | None = None,
        pace_source: str | None = None,
        indicios_per_hour: float | None = None,
    ) -> BatchSummary:
        checks: list[SourceCheck] = []
        loads: list[MunicipalityLoad] = []
        failures: list[tuple[str, str]] = []
        for ine in batch_codes(batch_id):
            entry = scope_municipality(ine)
            name = entry.cadastre.name if entry is not None else ine
            municipal = [
                self._idem(ine, failures),
                *self._flights(ine, failures),
                self._sentinel(ine, campaign_year, failures),
            ]
            checks.extend(sorted(municipal, key=lambda c: c.source))
            loads.append(self._load(ine, name, failures))
        return BatchSummary(
            batch_id=batch_id,
            checks=tuple(checks),
            loads=tuple(loads),
            minutes_per_stretch=minutes_per_stretch,
            pace_source=pace_source,
            indicios_per_hour=indicios_per_hour,
            failures=tuple(failures),
        )

    def _idem(self, ine: str, failures: list[tuple[str, str]]) -> SourceCheck:
        checked_on = self._layer_date(ine)
        try:
            pieces = self._pieces.get_pieces(ine)
        except TrailLayerUnavailableError:
            return SourceCheck(
                IDEM_SOURCE, ine, "no_legible", None, self._idem_url, "sin capa de vías pecuarias"
            )
        except Exception:  # noqa: BLE001 - un fichero ilegible es un fallo del municipio
            failures.append((ine, IDEM_SOURCE))
            return SourceCheck(
                IDEM_SOURCE, ine, "no_legible", checked_on, self._idem_url, UNREADABLE
            )
        own = {p.trail_code for p in pieces if p.trail_municipality_code == ine}
        layer = {p.trail_code for p in pieces}
        if not own:
            detail = f"0 vías (capa recortada: {_plural(len(layer), 'vía', 'vías')} de vecinos)"
            return SourceCheck(IDEM_SOURCE, ine, "no_cubre", checked_on, self._idem_url, detail)
        detail = (
            f"{_plural(len(own), 'vía', 'vías')} "
            f"(capa recortada: {_plural(len(layer), 'vía', 'vías')}, con tramos de vecinos)"
        )
        return SourceCheck(IDEM_SOURCE, ine, "cubre", checked_on, self._idem_url, detail)

    def _flights(self, ine: str, failures: list[tuple[str, str]]) -> list[SourceCheck]:
        try:
            manifest = self._series.get_series(ine)
        except Exception:  # noqa: BLE001
            failures.append((ine, "serie de vuelos"))
            return [self._flight_unreadable(ine, UNREADABLE)]
        if manifest is None:
            return [self._flight_unreadable(ine, "sin manifiesto de serie")]
        return self._flight_checks(ine, manifest)

    @staticmethod
    def _flight_unreadable(ine: str, detail: str) -> SourceCheck:
        # Sin manifiesto no se sabe qué vuelos hay: una sola fila para toda la serie.
        return SourceCheck("serie_vuelos", ine, "no_legible", None, None, detail)

    @staticmethod
    def _flight_checks(ine: str, manifest: SeriesManifest) -> list[SourceCheck]:
        total = manifest.window_count
        with_image: dict[str, int] = {}
        urls: dict[str, str] = {}
        dates: dict[str, date] = {}
        for stretch in manifest.stretches:
            for window in stretch.windows:
                for flight in window.flights:
                    if flight.image is None:
                        continue
                    key = str(flight.vintage)
                    with_image[key] = with_image.get(key, 0) + 1
                    prov = flight.image.provenance
                    urls.setdefault(key, _base_url(prov.url))
                    if key not in dates or prov.retrieved_at > dates[key]:
                        dates[key] = prov.retrieved_at
        manifest_day = max(dates.values()) if dates else None
        checks: list[SourceCheck] = []
        for vintage in manifest.series.flights:
            key = str(vintage)
            checks.append(
                SourceCheck(
                    f"vuelo:{key}",
                    ine,
                    "cubre",
                    dates.get(key),
                    urls.get(key),
                    f"{with_image.get(key, 0)} de {total} ventanas con imagen",
                )
            )
        for excluded in manifest.series.excluded:
            key = str(excluded.vintage)
            if excluded.reason == "sin_ventanas":
                state, detail = "no_legible", "sin ventanas probadas"
            else:
                state, detail = "no_cubre", f"0 de {excluded.windows_probed} ventanas con imagen"
            checks.append(
                SourceCheck(
                    f"vuelo:{key}",
                    ine,
                    state,  # type: ignore[arg-type]
                    manifest_day,
                    None,
                    detail,
                )
            )
        return checks

    def _sentinel(self, ine: str, year: int, failures: list[tuple[str, str]]) -> SourceCheck:
        source = f"sentinel2:{year}"
        try:
            index = self._scenes.campaign_scenes(ine, Campaign(year))
        except SentinelNdviUnavailableError as error:
            if error.reason == "sin_tesela":
                return SourceCheck(source, ine, "no_cubre", None, None, "ninguna tesela cubre")
            return SourceCheck(source, ine, "no_legible", None, None, "sin búsqueda en caché")
        except Exception:  # noqa: BLE001
            failures.append((ine, source))
            return SourceCheck(source, ine, "no_legible", None, None, UNREADABLE)
        provenance = index.search_provenance
        count = len(index.scenes)
        detail = f"{_plural(count, 'escena', 'escenas')} de {index.searched} buscadas"
        if index.failed:
            detail += f" ({index.failed} sin caché completa)"
        return SourceCheck(
            source,
            ine,
            "cubre" if count > 0 else "no_cubre",
            provenance.retrieved_at,
            _base_url(provenance.url),
            detail,
        )

    def _load(self, ine: str, name: str, failures: list[tuple[str, str]]) -> MunicipalityLoad:
        discrepancies: int | None = None
        indicios: int | None = None
        stretch_count: int | None = None
        candidates: int | None = None
        try:
            discrepancies = len(self._internal.get_report(ine).records)
        except DiscrepancyReportUnavailableError:
            pass
        except Exception:  # noqa: BLE001
            failures.append((ine, "informe interno de discrepancias"))
        try:
            indicios = len(published_indicio_ids(self._publishable.get_report(ine)))
        except DiscrepancyReportUnavailableError:
            pass
        except Exception:  # noqa: BLE001
            failures.append((ine, "informe publicable de discrepancias"))
        try:
            stretch_file = self._stretches.get_stretches(ine)
            if stretch_file is not None:
                stretch_count = sum(len(entry.stretches) for entry in stretch_file.indicios)
        except Exception:  # noqa: BLE001
            failures.append((ine, "tramos de indicio"))
        try:
            report = self._candidates.get_report(ine)
            if report is not None:
                candidates = len(report.candidates)
        except Exception:  # noqa: BLE001
            failures.append((ine, "candidatos a corte"))
        return MunicipalityLoad(ine, name, discrepancies, indicios, stretch_count, candidates)

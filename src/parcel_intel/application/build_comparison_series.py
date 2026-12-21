"""Serie completa de vuelos de las imágenes de comparación de un municipio, por lotes:
manifiesto v3 -- historia #860, ADR 0152.

Pide cada vuelo de `SERIES_CANDIDATES` en cada ventana de cada tramo, en orden determinista
(tramo, ventana, candidato). Una imagen blanca (`OrthophotoNotCoveredError`) es «sin
cobertura»; cualquier otra excepción es un fallo y el municipio falla entero, sin escribir:
un fallo nunca se toma por blanco (no excluye el vuelo)."""

import hashlib
from collections import Counter
from collections.abc import Sequence

from parcel_intel.application.build_municipal_comparisons import MunicipalWindowLimitError
from parcel_intel.domain.comparison_image import (
    DECLARED_GAPS,
    FLIGHTS,
    MAX_WINDOWS_PER_MUNICIPALITY,
    StretchRequest,
    attribution_for,
    comparison_windows,
    stretch_pixels,
)
from parcel_intel.domain.comparison_series import (
    MAX_SERIES_REQUESTS_PER_MUNICIPALITY,
    SERIES_CANDIDATES,
    SERIES_POLICY,
    SeriesFlight,
    SeriesImage,
    SeriesManifest,
    SeriesWindow,
    StretchSeries,
    flight_series,
)
from parcel_intel.domain.orthophoto import HistoricalVintage, OrthophotoWindow
from parcel_intel.ports.comparison_series import ComparisonSeriesSink
from parcel_intel.ports.errors import OrthophotoNotCoveredError
from parcel_intel.ports.orthophoto import OrthophotoWindowPort


class SeriesRequestLimitError(Exception):
    """Ventanas x candidatos superan el tope de peticiones por municipio; no se pidió nada."""

    def __init__(self, windows: int, requests: int) -> None:
        super().__init__(
            f"{windows} ventanas x {len(SERIES_CANDIDATES)} vuelos = {requests} peticiones "
            f"superan el tope de {MAX_SERIES_REQUESTS_PER_MUNICIPALITY} por municipio"
        )
        self.windows = windows
        self.requests = requests


class SeriesFailuresError(Exception):
    """Alguna petición falló; el manifiesto no se escribió."""

    def __init__(self, failures: tuple[tuple[str, HistoricalVintage, str], ...]) -> None:
        # (id del tramo, vuelo, tipo de error)
        super().__init__(f"{len(failures)} peticiones fallidas")
        self.failures = failures


_Planned = tuple[StretchRequest, tuple[OrthophotoWindow, ...] | None]
_Probe = dict[HistoricalVintage, SeriesImage | None]


class BuildComparisonSeriesUseCase:
    def __init__(self, orthophotos: OrthophotoWindowPort, sink: ComparisonSeriesSink) -> None:
        self._orthophotos = orthophotos
        self._sink = sink

    def execute(self, municipality_code: str, requests: Sequence[StretchRequest]) -> SeriesManifest:
        ordered = tuple(sorted(requests, key=lambda request: request.stretch_id))
        ids = [request.stretch_id for request in ordered]
        if len(set(ids)) != len(ids):
            raise ValueError("hay ids de tramo repetidos")
        if any(request.municipality_code != municipality_code for request in ordered):
            raise ValueError(f"hay tramos que no son del municipio {municipality_code}")

        # Todo lo puro primero: ni una petición si el municipio se pasa de algún tope.
        planned: list[_Planned] = [
            (request, comparison_windows(request.stretch))  # DegenerateStretchError
            for request in ordered
        ]
        windows = sum(len(w) for _, w in planned if w is not None)
        if windows > MAX_WINDOWS_PER_MUNICIPALITY:
            raise MunicipalWindowLimitError(windows)
        requests_needed = windows * len(SERIES_CANDIDATES)
        if requests_needed > MAX_SERIES_REQUESTS_PER_MUNICIPALITY:
            raise SeriesRequestLimitError(windows, requests_needed)

        failures: list[tuple[str, HistoricalVintage, str]] = []
        probes: list[list[_Probe]] = []
        for request, stretch_windows in planned:
            probes.append(
                [self._probe(request.stretch_id, w, failures) for w in stretch_windows or ()]
            )
        if failures:
            raise SeriesFailuresError(tuple(failures))

        covered: Counter[HistoricalVintage] = Counter(
            vintage
            for stretch_probes in probes
            for probe in stretch_probes
            for vintage, image in probe.items()
            if image is not None
        )
        series = flight_series(covered, windows)
        stretches = tuple(
            self._stretch(request, stretch_windows, stretch_probes, series.flights)
            for (request, stretch_windows), stretch_probes in zip(planned, probes, strict=True)
        )
        manifest = SeriesManifest(
            municipality_code, SERIES_POLICY, series, DECLARED_GAPS, stretches
        )
        self._sink.write(manifest)
        return manifest

    def _probe(
        self,
        stretch_id: str,
        window: OrthophotoWindow,
        failures: list[tuple[str, HistoricalVintage, str]],
    ) -> _Probe:
        probe: _Probe = {}
        for vintage in SERIES_CANDIDATES:
            try:
                ortho = self._orthophotos.get_orthophoto_window(window, vintage)
            except OrthophotoNotCoveredError:
                probe[vintage] = None
                continue
            except Exception as error:  # un fallo no es falta de cobertura (CA7)
                failures.append((stretch_id, vintage, type(error).__name__))
                continue
            probe[vintage] = SeriesImage(
                sha256=hashlib.sha256(ortho.image).hexdigest(),
                byte_size=len(ortho.image),
                provenance=ortho.provenance,
            )
        return probe

    @staticmethod
    def _stretch(
        request: StretchRequest,
        windows: tuple[OrthophotoWindow, ...] | None,
        probes: list[_Probe],
        flights: tuple[HistoricalVintage, ...],
    ) -> StretchSeries:
        if windows is None:
            return StretchSeries(request.stretch_id, "tramo_demasiado_largo", ())
        return StretchSeries(
            request.stretch_id,
            "generada",
            tuple(
                SeriesWindow(
                    window,
                    stretch_pixels(request.stretch, window),
                    tuple(
                        SeriesFlight(
                            vintage=vintage,
                            period=FLIGHTS[vintage].period,
                            resolution_m=FLIGHTS[vintage].resolution_m,
                            attribution=attribution_for(vintage),
                            image=probe[vintage],
                        )
                        for vintage in flights
                    ),
                )
                for window, probe in zip(windows, probes, strict=True)
            ),
        )

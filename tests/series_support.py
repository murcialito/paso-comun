"""Doble común y **declarado sintético** del manifiesto v3 (serie completa de vuelos) para los
tests de `publicar-candidatos` (historia #879, ADR 0155; lección de #316/1668).

`derive_series` convierte un manifiesto v2 de las fixtures en un v3 coherente con él: las
mismas ventanas, ids y trazo, con los vuelos de sus imágenes como serie. No viene de ningún
fichero real ni de ninguna petición: sirve para que los tests de las historias que ya publicaban
tramos sigan pasando sin tocar sus aserciones, y para probar el recorrido sin red."""

import dataclasses

from parcel_intel.adapters.comparison_windows.router import comparison_window_url
from parcel_intel.domain.comparison_image import (
    DECLARED_GAPS,
    FLIGHTS,
    ComparisonManifest,
    attribution_for,
)
from parcel_intel.domain.comparison_series import (
    SERIES_POLICY,
    SeriesFlight,
    SeriesImage,
    SeriesManifest,
    SeriesWindow,
    StretchSeries,
    flight_series,
)
from parcel_intel.domain.orthophoto import HistoricalVintage
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.comparison_manifest_source import ComparisonManifestSource
from parcel_intel.ports.comparison_series import ComparisonSeriesSource


def derive_series(
    manifest: ComparisonManifest, extra: tuple[HistoricalVintage, ...] = ()
) -> SeriesManifest:
    """Sintético: el v3 que corresponde al v2 `manifest`. Los vuelos de `extra` (p. ej. 2012 o
    2024, que el v2 no pide) llevan una imagen sintética en las ventanas de lugar par (la 1.ª,
    la 3.ª…) y quedan sin cobertura en las demás."""
    covered: dict[HistoricalVintage, int] = {}
    probed = sum(len(stretch.windows) for stretch in manifest.stretches)
    for vintage in extra:
        covered[vintage] = (probed + 1) // 2
    for stretch in manifest.stretches:
        for window in stretch.windows:
            for image in window.images:
                covered[image.vintage] = covered.get(image.vintage, 0) + 1
    series = flight_series(covered, probed)
    stretches: list[StretchSeries] = []
    position = -1
    for stretch in sorted(manifest.stretches, key=lambda item: item.stretch_id):
        windows: list[SeriesWindow] = []
        for window in stretch.windows:
            position += 1
            by_vintage = {image.vintage: image for image in window.images}
            base = window.images[0] if window.images else None
            flights: list[SeriesFlight] = []
            for vintage in series.flights:
                source = by_vintage.get(vintage)
                if source is None and vintage in extra and base is not None and position % 2 == 0:
                    source = dataclasses.replace(
                        base,
                        vintage=vintage,
                        provenance=dataclasses.replace(
                            base.provenance,
                            source=FLIGHTS[vintage].source,
                            license="CC BY 4.0",
                            redistribution=Redistribution.PUBLIC,
                        ),
                    )
                series_image: SeriesImage | None = None
                if source is not None:
                    series_image = SeriesImage(
                        sha256=source.sha256,
                        byte_size=source.byte_size,
                        provenance=Provenance(
                            source=source.provenance.source,
                            url=comparison_window_url(window.window, vintage),
                            retrieved_at=source.provenance.retrieved_at,
                            license=source.provenance.license,
                            redistribution=source.provenance.redistribution,
                        ),
                    )
                flights.append(
                    SeriesFlight(
                        vintage=vintage,
                        period=FLIGHTS[vintage].period,
                        resolution_m=FLIGHTS[vintage].resolution_m,
                        attribution=attribution_for(vintage),
                        image=series_image,
                    )
                )
            windows.append(SeriesWindow(window.window, window.stretch_px, tuple(flights)))
        stretches.append(StretchSeries(stretch.stretch_id, stretch.status, tuple(windows)))
    return SeriesManifest(
        municipality_code=manifest.municipality_code,
        policy=SERIES_POLICY,
        series=series,
        gaps=DECLARED_GAPS,
        stretches=tuple(stretches),
    )


class FakeSeriesSource:
    """Sintético: `get_series` devuelve el v3 derivado del v2 de `ComparisonManifestSource`."""

    def __init__(self, comparisons: ComparisonManifestSource) -> None:
        self._comparisons = comparisons

    def get_series(self, municipality_code: str) -> SeriesManifest | None:
        manifest = self._comparisons.get_manifest(municipality_code)
        return None if manifest is None else derive_series(manifest)


class FallbackSeriesSource:
    """Sintético: el v3 de `primary` si lo tiene; si no, el derivado del v2. Lo pone la fixture
    automática de `tests/conftest.py` en `publicar-candidatos` para las historias anteriores a
    #879, que no tienen manifiesto v3 en sus fixtures."""

    def __init__(
        self, primary: ComparisonSeriesSource, comparisons: ComparisonManifestSource
    ) -> None:
        self._primary = primary
        self._fake = FakeSeriesSource(comparisons)

    def get_series(self, municipality_code: str) -> SeriesManifest | None:
        return self._primary.get_series(municipality_code) or self._fake.get_series(
            municipality_code
        )

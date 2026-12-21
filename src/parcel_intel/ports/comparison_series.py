from typing import Protocol

from parcel_intel.domain.comparison_series import SeriesManifest


class ComparisonSeriesSink(Protocol):
    """Capacidad: dejar el manifiesto interno v3 (serie completa de vuelos) de un municipio
    (historia #860, ADR 0152)."""

    def write(self, manifest: SeriesManifest) -> None:
        """Todo o nada: si falla, no deja manifiesto nuevo ni a medias y el anterior sigue
        igual."""
        ...


class ComparisonSeriesSource(Protocol):
    """Capacidad: leer el manifiesto interno v3 de un municipio (lo consume #861)."""

    def get_series(self, municipality_code: str) -> SeriesManifest | None:
        """`None` si el municipio no tiene manifiesto; `ComparisonManifestFileError` si lo
        tiene y no es válido."""
        ...

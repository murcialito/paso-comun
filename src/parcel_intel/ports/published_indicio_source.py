"""Port de lectura de los indicios ya publicados (historia #563)."""

from typing import Protocol

from parcel_intel.domain.indicio_package import PublishedIndicioFile


class PublishedIndicioSource(Protocol):
    """Capacidad: leer `site/datos/discrepancias/<ine>.geojson` de un municipio."""

    def read(self, municipality_code: str) -> PublishedIndicioFile | None:
        """`None` si el municipio no tiene fichero publicado. Lanza
        `PublishedIndicioFileError` (motivo fijo) si existe y no es legible."""
        ...

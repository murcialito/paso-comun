"""Publicación del eje aproximado de cada vía pecuaria (historia #1148, ADR 0184)."""

from typing import Protocol

from parcel_intel.domain.livestock_trail_route import PublishedAxisFile, RouteSet
from parcel_intel.ports.staged_publication import StagedPublication


class LivestockTrailAxisSink(Protocol):
    """Capacidad: escribir el fichero estático de ejes y su procedencia."""

    def prepare(self, routes: RouteSet) -> StagedPublication[PublishedAxisFile]:
        """Deja los dos ficheros listos sin tocar lo publicado; los coloca `commit` (#1156)."""
        ...

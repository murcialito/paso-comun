"""Publicación de las vías pecuarias unidas por `CD_VP` (historia #404, ADR 0083)."""

from typing import Protocol

from parcel_intel.domain.livestock_trail_route import PublishedRouteFile, RouteSet
from parcel_intel.ports.staged_publication import StagedPublication


class LivestockTrailRouteSink(Protocol):
    """Capacidad: escribir el fichero estático de vías y su procedencia."""

    def prepare(self, routes: RouteSet) -> StagedPublication[PublishedRouteFile]:
        """Deja los dos ficheros listos sin tocar lo publicado; los coloca `commit` (#1156)."""
        ...

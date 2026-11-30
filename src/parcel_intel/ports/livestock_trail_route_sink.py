"""Publicación de las vías pecuarias unidas por `CD_VP` (historia #404, ADR 0083)."""

from typing import Protocol

from parcel_intel.domain.livestock_trail_route import PublishedRouteFile, RouteSet


class LivestockTrailRouteSink(Protocol):
    """Capacidad: escribir el fichero estático de vías y su procedencia."""

    def publish(self, routes: RouteSet) -> PublishedRouteFile:
        """Escribe vias.json y su .procedencia.json, los dos o ninguno."""
        ...

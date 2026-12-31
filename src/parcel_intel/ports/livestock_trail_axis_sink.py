"""Publicación del eje aproximado de cada vía pecuaria (historia #1148, ADR 0184)."""

from typing import Protocol

from parcel_intel.domain.livestock_trail_route import PublishedAxisFile, RouteSet


class LivestockTrailAxisSink(Protocol):
    """Capacidad: escribir el fichero estático de ejes y su procedencia."""

    def publish(self, routes: RouteSet) -> PublishedAxisFile:
        """Escribe ejes.json y su .procedencia.json, los dos o ninguno."""
        ...

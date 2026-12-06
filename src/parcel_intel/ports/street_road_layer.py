from typing import Protocol

from parcel_intel.domain.street_directory_citation import StreetRoadLayerSnapshot


class StreetRoadLayerSource(Protocol):
    """Capacidad: leer la capa INTERNA de caminos del callejero de un municipio (#624), para
    la cita de los indicios (historia #625, ADR 0117)."""

    def read(self, municipality_code: str) -> StreetRoadLayerSnapshot:
        """Sin fichero -> `StreetRoadLayerUnavailableError`. Fichero que no vale ->
        `StreetRoadLayerInvalidError` con un motivo fijo (campo y posición de la feature, nunca
        el valor), y `other_municipality=True` si la capa es de otro municipio."""
        ...

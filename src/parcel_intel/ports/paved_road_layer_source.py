from typing import Protocol

from parcel_intel.domain.road_crossing import PavedRoadLayerSnapshot


class PavedRoadLayerSource(Protocol):
    """Capacidad: leer la capa derivada de red asfaltada del IGN de un municipio (historia
    #850, ADR 0150), con todos sus tramos, ficticios incluidos."""

    def read(self, municipality_code: str) -> PavedRoadLayerSnapshot | None:
        """`None` si no hay fichero. Un fichero no válido lanza `PavedRoadLayerInvalidError`."""
        ...

    def sha256(self, municipality_code: str) -> str | None:
        """sha256 de los bytes del fichero, `None` si no hay."""
        ...

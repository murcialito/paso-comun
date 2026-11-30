from typing import Protocol

from parcel_intel.domain.built_zone import ConstructionsInArea
from parcel_intel.domain.geometry import BBox


class ConstructionsInAreaPort(Protocol):
    """Capacidad: huellas de las construcciones (edificios y otras construcciones) que un
    proveedor devuelve para un bbox en EPSG:25830, sin referencias ni atributos (historia
    #414). No es `BuildingGeometryPort` (ADR 0002): aquel da los edificios de una referencia
    catastral; este es por área y no expone referencias."""

    def get_constructions_in_bbox(self, bbox: BBox) -> ConstructionsInArea:
        """Mismos errores que `ParcelsInAreaPort`: `AreaQueryLimitExceededError`,
        `TruncatedAreaQueryError`, `CadastralServiceError`. Nunca una lista parcial en
        silencio."""
        ...

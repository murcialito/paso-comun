from typing import Protocol

from parcel_intel.domain.planning_stretch import PlanningLayerSnapshot


class PlanningLayerSource(Protocol):
    """Capacidad: leer la capa derivada de planeamiento de un municipio (historia #398),
    para cruzarla con los trozos de los indicios (historia #415)."""

    def read(self, municipality_code: str) -> PlanningLayerSnapshot:
        """Lee la capa derivada de #398. Sin fichero -> `PlanningLayerUnavailableError`.
        Fichero no válido -> `PlanningLayerInvalidError(municipality_code, motivo)` (motivo
        sin valores)."""
        ...

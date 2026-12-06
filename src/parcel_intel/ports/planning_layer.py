from typing import Protocol

from parcel_intel.domain.planning_zone import DerivedPlanningLayer


class MunicipalPlanningLayerPort(Protocol):
    """Capacidad: capa derivada de planeamiento de un municipio, para publicarla
    (historia #401, ADR 0118)."""

    def get_layer(self, municipality_code: str) -> DerivedPlanningLayer:
        """`PlanningLayerUnavailableError` si no hay fichero. Un fichero que existe y no
        vale es un fallo real (error del adapter), nunca «ausente»."""
        ...

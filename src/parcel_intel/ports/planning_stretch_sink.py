from typing import Protocol

from parcel_intel.domain.planning_stretch import MunicipalPlanningStretchReport


class PlanningStretchSink(Protocol):
    """Capacidad: guardar el informe INTERNO de planeamiento por trozo de un municipio
    (historia #415). Lleva `record_id`: nunca se publica (ADR 0057)."""

    def write(self, report: MunicipalPlanningStretchReport) -> None: ...

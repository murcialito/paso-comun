from typing import Protocol

from parcel_intel.domain.planning_stretch import MunicipalPlanningStretchReport


class PlanningStretchSource(Protocol):
    """Capacidad: leer el informe INTERNO de planeamiento por trozo de un municipio (#415,
    ADR 0096). Lo usa la retirada de trozos de `publicar-discrepancias` (historia #416)."""

    def get_report(self, municipality_code: str) -> MunicipalPlanningStretchReport | None:
        """`None` si no hay fichero. Un fichero ilegible o fuera de forma lanza
        `PlanningStretchFileUnreadableError` (nunca `None`)."""
        ...

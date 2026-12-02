from dataclasses import dataclass

from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.planning_polygon import PLANNING_NOTICE, PlanningPolygon
from parcel_intel.domain.provenance import Provenance


@dataclass(frozen=True)
class ClippedPlanningPolygon:
    """Parte de un polígono de planeamiento que cae dentro de un término municipal."""

    source: PlanningPolygon
    geometry: Geometry  # recortada, EPSG:25830, nunca vacía
    area_m2: float

    @property
    def provenance(self) -> Provenance:
        return self.source.provenance


@dataclass(frozen=True)
class MunicipalPlanningLayer:
    """Planeamiento de IDEM recortado al término de un municipio (historia #398).

    `polygons` vacía = «sin planeamiento»: resultado válido, no un error.
    Orden `(categoría, id)`."""

    municipality: MunicipalBoundary
    polygons: tuple[ClippedPlanningPolygon, ...]
    notice: str = PLANNING_NOTICE

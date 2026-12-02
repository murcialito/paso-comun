from collections.abc import Sequence

from parcel_intel.domain.geometry import polygon_area
from parcel_intel.domain.municipal_planning import ClippedPlanningPolygon, MunicipalPlanningLayer
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.ports.municipal_boundary import MunicipalBoundaryPort
from parcel_intel.ports.planning_polygon import PlanningPolygonPort
from parcel_intel.ports.polygon_clipping import PolygonClippingPort

_SRID = 25830


class BuildMunicipalPlanningLayersUseCase:
    """Una capa de planeamiento por municipio, recortada a su término (historia #398).

    Un municipio sin polígonos da una capa vacía (resultado válido). Sin LLM ni red
    propia: todo entra por ports."""

    def __init__(
        self,
        boundaries: MunicipalBoundaryPort,
        planning: PlanningPolygonPort,
        clipper: PolygonClippingPort,
    ) -> None:
        self._boundaries = boundaries
        self._planning = planning
        self._clipper = clipper

    def execute(self, ine_codes: Sequence[str]) -> tuple[MunicipalPlanningLayer, ...]:
        boundaries = self._boundaries.get_municipal_boundaries(ine_codes)
        return tuple(self._layer(boundary) for boundary in boundaries)

    def _layer(self, boundary: MunicipalBoundary) -> MunicipalPlanningLayer:
        if boundary.geometry.srid != _SRID:
            raise ValueError(
                f"el límite de {boundary.ine_code} está en EPSG:{boundary.geometry.srid}, "
                f"se esperaba EPSG:{_SRID}"
            )
        pieces: list[ClippedPlanningPolygon] = []
        for polygon in self._planning.get_municipality_planning_polygons(boundary.ine_code):
            if polygon.geometry.srid != _SRID:
                raise ValueError(
                    f"el polígono {polygon.record_id} está en EPSG:{polygon.geometry.srid}, "
                    f"se esperaba EPSG:{_SRID}"
                )
            clipped = self._clipper.clip(polygon.geometry, boundary.geometry)
            if not clipped.rings:
                continue
            pieces.append(
                ClippedPlanningPolygon(
                    source=polygon, geometry=clipped, area_m2=polygon_area(clipped)
                )
            )
        pieces.sort(key=lambda p: (p.source.category.value, p.source.record_id))
        return MunicipalPlanningLayer(municipality=boundary, polygons=tuple(pieces))

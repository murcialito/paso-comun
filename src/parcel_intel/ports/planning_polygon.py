from typing import Protocol

from parcel_intel.domain.planning_polygon import PlanningPolygon


class PlanningPolygonPort(Protocol):
    """Capacidad: todos los polígonos de clasificación del suelo de un municipio
    (historia #398). Distinta de `LandClassificationPort`, que consulta por parcela."""

    def get_municipality_planning_polygons(self, municipality_code: str) -> list[PlanningPolygon]:
        """`municipality_code` es el INE de 5 dígitos. Lista vacía si el municipio no
        tiene polígonos: resultado válido, no una excepción."""
        ...

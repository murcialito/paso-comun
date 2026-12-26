"""Ports de la señal interna de vial de OSM (historia #1029, ADR 0171)."""

from collections.abc import Sequence
from datetime import date
from typing import Protocol

from parcel_intel.domain.osm_road_overlap import RoadOverlapAssessment, StoredRoadOverlaps


class OsmRoadOverlapStore(Protocol):
    """Capacidad: guardar el fichero INTERNO `viales_osm_interno@1` de cada municipio."""

    def write(self, assessments: Sequence[RoadOverlapAssessment], computed_on: date) -> int:
        """Todo o nada entre municipios: valida y serializa todos antes de escribir el primero;
        devuelve los ficheros escritos. Un fallo lanza `OsmRoadOverlapWriteError` (texto fijo)."""
        ...


class OsmRoadOverlapSource(Protocol):
    """Capacidad: leer el fichero interno de un municipio (lo usa el armado del backoffice)."""

    def read(self, municipality_code: str) -> StoredRoadOverlaps | None:
        """`None` si no hay fichero. Uno que no vale lanza `OsmRoadOverlapFileError`."""
        ...

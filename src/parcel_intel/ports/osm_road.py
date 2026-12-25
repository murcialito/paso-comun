from typing import Protocol

from parcel_intel.domain.geometry import BBox
from parcel_intel.domain.osm_road import OsmRoadClass, OsmRoadDownload


class OsmRoadDataUnavailableError(Exception):
    """No hay datos de viales para esa clase: caché ausente con `--sin-red`, canal caído o
    respuesta no válida. Nunca se traduce en «cero viales»."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class OsmRoadPort(Protocol):
    """Capacidad: viales de OSM de una clase dentro de una caja (historia #1028)."""

    def get_roads_in_bbox(self, bbox: BBox, road_class: OsmRoadClass) -> OsmRoadDownload:
        """`bbox` es la caja del término en EPSG:25830; el adapter la amplía. Lanza
        `OsmRoadDataUnavailableError` si no puede dar una descarga válida."""
        ...

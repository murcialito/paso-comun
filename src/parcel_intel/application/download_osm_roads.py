"""Descarga de los viales de OSM por municipio y clase (historia #1028, ADR de #1019).

Una clase que falla no frena las otras ni los otros municipios: se anota como fallo con su
motivo y nunca como «cero viales»."""

from collections.abc import Sequence
from dataclasses import dataclass

from parcel_intel.domain.geometry import bbox_with_margin
from parcel_intel.domain.osm_road import OSM_ROAD_CLASSES, OsmRoadClass, OsmRoadDownload
from parcel_intel.ports.municipal_boundary import MunicipalBoundaryPort
from parcel_intel.ports.osm_road import OsmRoadDataUnavailableError, OsmRoadPort


@dataclass(frozen=True)
class RoadClassFailure:
    road_class: OsmRoadClass
    reason: str


@dataclass(frozen=True)
class MunicipalRoadDownloads:
    ine_code: str
    name: str
    downloads: tuple[OsmRoadDownload, ...]
    failures: tuple[RoadClassFailure, ...]

    @property
    def complete(self) -> bool:
        return not self.failures and len(self.downloads) == len(OSM_ROAD_CLASSES)

    @property
    def base_timestamp(self) -> str | None:
        """Marca de la base de OSM más antigua de las descargas (None sin descargas)."""
        return min((d.data_timestamp for d in self.downloads), default=None)


class DownloadOsmRoadsUseCase:
    def __init__(self, roads: OsmRoadPort, boundaries: MunicipalBoundaryPort) -> None:
        self._roads = roads
        self._boundaries = boundaries

    def execute(self, ine_codes: Sequence[str]) -> list[MunicipalRoadDownloads]:
        results: list[MunicipalRoadDownloads] = []
        for boundary in self._boundaries.get_municipal_boundaries(ine_codes):
            bbox = bbox_with_margin(boundary.geometry, 0.0)
            downloads: list[OsmRoadDownload] = []
            failures: list[RoadClassFailure] = []
            for road_class in OSM_ROAD_CLASSES:
                try:
                    downloads.append(self._roads.get_roads_in_bbox(bbox, road_class))
                except OsmRoadDataUnavailableError as error:
                    failures.append(RoadClassFailure(road_class, error.reason))
            results.append(
                MunicipalRoadDownloads(
                    boundary.ine_code, boundary.name, tuple(downloads), tuple(failures)
                )
            )
        return results

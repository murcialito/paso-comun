from collections.abc import Sequence
from datetime import date

from parcel_intel.application.download_osm_roads import DownloadOsmRoadsUseCase
from parcel_intel.domain.geometry import BBox, Geometry
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.osm_road import OSM_ROAD_CLASSES, OsmRoad, OsmRoadClass, OsmRoadDownload
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.osm_road import OsmRoadDataUnavailableError

PROVENANCE = Provenance("OSM", "u", date(2026, 12, 25), "ODbL 1.0", Redistribution.INTERNAL_ONLY)


class FakeBoundaries:
    def get_municipal_boundaries(self, ine_codes: Sequence[str]) -> list[MunicipalBoundary]:
        ring = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 0.0))
        return [
            MunicipalBoundary(code, f"M{code}", Geometry(rings=(ring,), srid=25830), PROVENANCE)
            for code in ine_codes
        ]


class FakeRoads:
    def __init__(self, failing: set[OsmRoadClass]) -> None:
        self.failing = failing
        self.boxes: list[BBox] = []

    def get_roads_in_bbox(self, bbox: BBox, road_class: OsmRoadClass) -> OsmRoadDownload:
        self.boxes.append(bbox)
        if road_class in self.failing:
            raise OsmRoadDataUnavailableError("boom")
        road = OsmRoad(road_class, ((0.0, 0.0), (1.0, 1.0)))
        return OsmRoadDownload(
            road_class, bbox, (road,), PROVENANCE, f"2026-12-2{len(self.boxes) % 9}"
        )


def test_una_clase_que_falla_no_frena_las_otras_ni_el_otro_municipio() -> None:
    roads = FakeRoads({"service"})
    results = DownloadOsmRoadsUseCase(roads, FakeBoundaries()).execute(["28001", "28002"])
    assert [r.ine_code for r in results] == ["28001", "28002"]
    for result in results:
        assert not result.complete
        assert [f.road_class for f in result.failures] == ["service"]
        assert len(result.downloads) == len(OSM_ROAD_CLASSES) - 1
    assert len(roads.boxes) == 18 and roads.boxes[0] == (0.0, 0.0, 10.0, 10.0)


def test_completo_y_base_mas_antigua() -> None:
    (result,) = DownloadOsmRoadsUseCase(FakeRoads(set()), FakeBoundaries()).execute(["28001"])
    assert result.complete and result.failures == ()
    assert result.base_timestamp == min(d.data_timestamp for d in result.downloads)

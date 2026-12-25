from datetime import date

import pytest

from parcel_intel.domain.osm_road import OSM_ROAD_CLASSES, OsmRoad, OsmRoadDownload
from parcel_intel.domain.provenance import Provenance, Redistribution


def _provenance(
    redistribution: Redistribution = Redistribution.INTERNAL_ONLY, license: str = "ODbL 1.0"
) -> Provenance:
    return Provenance(
        source="OpenStreetMap (Overpass API)",
        url="https://overpass-api.de/api/interpreter",
        retrieved_at=date(2026, 12, 25),
        license=license,
        redistribution=redistribution,
    )


def test_el_orden_de_las_clases_es_el_de_la_historia() -> None:
    assert OSM_ROAD_CLASSES[0] == "motorway" and OSM_ROAD_CLASSES[-1] == "track"
    assert len(OSM_ROAD_CLASSES) == 9 and "path" not in OSM_ROAD_CLASSES


def test_un_vial_exige_dos_puntos_finitos_y_clase_conocida() -> None:
    OsmRoad("track", ((0.0, 0.0), (1.0, 1.0)))
    with pytest.raises(ValueError):
        OsmRoad("track", ((0.0, 0.0),))
    with pytest.raises(ValueError):
        OsmRoad("track", ((0.0, 0.0), (float("nan"), 1.0)))
    with pytest.raises(ValueError):
        OsmRoad("path", ((0.0, 0.0), (1.0, 1.0)))  # type: ignore[arg-type]


def test_una_descarga_es_interna_odbl_con_marca_y_de_una_sola_clase() -> None:
    road = OsmRoad("track", ((0.0, 0.0), (1.0, 1.0)))
    box = (0.0, 0.0, 1.0, 1.0)
    OsmRoadDownload("track", box, (road,), _provenance(), "2026-12-25T10:00:00Z")
    with pytest.raises(ValueError):
        OsmRoadDownload("service", box, (road,), _provenance(), "t")
    with pytest.raises(ValueError):
        OsmRoadDownload("track", box, (road,), _provenance(Redistribution.PUBLIC), "t")
    with pytest.raises(ValueError):
        OsmRoadDownload("track", box, (road,), _provenance(license="CC0"), "t")
    with pytest.raises(ValueError):
        OsmRoadDownload("track", box, (road,), _provenance(), "")

import copy
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.adapters.published_layers.projection import PyprojMetricProjection
from parcel_intel.adapters.shapely_geometry.line_proximity_cover import ShapelyLineProximityCover
from parcel_intel.application.assess_osm_road_overlaps import (
    AssessOsmRoadOverlapsUseCase,
    RecordOsmRoadOverlapsUseCase,
)
from parcel_intel.domain.geometry import BBox, Geometry, expand_bbox
from parcel_intel.domain.indicio_package import PublishedIndicioFile
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.osm_road import OSM_ROAD_CLASSES, OsmRoad, OsmRoadClass, OsmRoadDownload
from parcel_intel.domain.osm_road_overlap import RoadOverlapAssessment, StretchRoadOverlap
from parcel_intel.domain.physical_barrier import OSM_BBOX_PAD_M, OSM_LICENSE, OSM_SOURCE
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.errors import MunicipalBoundaryUnusableError
from parcel_intel.ports.osm_road import OsmRoadDataUnavailableError
from tests.fixtures.backoffice_indicios.generar import (
    ID_A,
    ID_B,
    ID_D,
    INE,
    discrepancias_document,
    write_published,
)
from tests.osm_road_overlap_support import (
    TRAMO_A,
    LonLat,
    crossing,
    lonlat,
    metric,
    parallel,
)

D1 = date(2026, 12, 25)
REGION: BBox = (467000.0, 4438000.0, 472000.0, 4440500.0)


class FakeRoads:
    def __init__(
        self,
        ways: dict[str, list[list[LonLat]]],
        missing: tuple[str, ...] = (),
        pad_m: float = OSM_BBOX_PAD_M,
    ) -> None:
        self._ways = ways
        self._missing = missing
        self._pad = pad_m
        self.requests: list[str] = []

    def get_roads_in_bbox(self, bbox: BBox, road_class: OsmRoadClass) -> OsmRoadDownload:
        self.requests.append(road_class)
        if road_class in self._missing:
            raise OsmRoadDataUnavailableError("sin caché")
        roads = tuple(OsmRoad(road_class, tuple(metric(w))) for w in self._ways.get(road_class, []))
        provenance = Provenance(
            OSM_SOURCE, f"https://example.invalid/{road_class}", D1, OSM_LICENSE,
            Redistribution.INTERNAL_ONLY,
        )  # fmt: skip
        return OsmRoadDownload(
            road_class, expand_bbox(bbox, self._pad), roads, provenance,
            f"2026-12-2{OSM_ROAD_CLASSES.index(road_class) % 5}T10:00:00Z",
            f"{OSM_ROAD_CLASSES.index(road_class):064x}",
        )  # fmt: skip


class FakeBoundaries:
    def __init__(self, usable: bool = True) -> None:
        self._usable = usable

    def get_municipal_boundaries(self, ine_codes: Sequence[str]) -> list[MunicipalBoundary]:
        if not self._usable:
            raise MunicipalBoundaryUnusableError("sin caché")
        x0, y0, x1, y1 = REGION
        ring = ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))
        provenance = Provenance("IGN", "https://example.invalid", D1)
        return [MunicipalBoundary(ine_codes[0], "Municipio", Geometry((ring,), 25830), provenance)]


def _pub_doc() -> dict[str, Any]:
    document: dict[str, Any] = copy.deepcopy(discrepancias_document())
    return document


def _assessor(
    roads: FakeRoads, boundaries: FakeBoundaries | None = None
) -> AssessOsmRoadOverlapsUseCase:
    return AssessOsmRoadOverlapsUseCase(
        roads, boundaries or FakeBoundaries(), PyprojMetricProjection(), ShapelyLineProximityCover()
    )


def _file(tmp_path: Path, document: dict[str, Any] | None = None) -> PublishedIndicioFile:
    root = tmp_path / "pub"
    write_published(root, document)
    file = PublishedIndicioFileReader(root).read(INE)
    assert file is not None
    return file


def _by_id(assessment: RoadOverlapAssessment) -> dict[str, StretchRoadOverlap]:
    return {s.tramo_id: s for s in assessment.stretches}


def _line_of(document: dict[str, Any], index: int) -> list[LonLat]:
    features = document["features"]
    return [(p[0], p[1]) for p in features[index]["geometry"]["coordinates"]]


def test_ca1_paralelo_marca_vial_con_clase_dominante(tmp_path: Path) -> None:
    ways = {"track": [parallel(TRAMO_A, 5.0)], "service": [parallel(TRAMO_A, -4.0)]}
    result = _assessor(FakeRoads(ways)).assess(_file(tmp_path))
    found = _by_id(result)[ID_A]
    assert found.status == "vial" and found.fraction == pytest.approx(1.0, abs=0.01)
    assert found.dominant_class == "service"  # empate de metros: la primera de la lista
    assert found.near_m == pytest.approx(found.length_m, abs=0.5)
    assert result.osm is not None and len(result.osm.downloads) == 9
    assert result.osm.base_osm == "2026-12-20T10:00:00Z"  # la más antigua


def test_ca2_cruce_perpendicular_y_a_45_son_no(tmp_path: Path) -> None:
    document = _pub_doc()
    # B y D miden unos 200 m: un vial las cruza por el punto medio, a 90° y a 45°
    ways = {
        "secondary": [crossing(_line_of(document, 1), 90.0)],
        "track": [crossing(_line_of(document, 3), 45.0)],
    }
    result = _assessor(FakeRoads(ways)).assess(_file(tmp_path))
    b, d = _by_id(result)[ID_B], _by_id(result)[ID_D]
    assert d.status == "no" and d.near_m is not None and 20.0 < d.near_m < 49.0
    assert b.status == "no" and b.near_m is not None and 15.0 < b.near_m < 49.0
    assert ID_A in _by_id(result) and _by_id(result)[ID_A].status == "no"


def test_ca2_multiparte_cuenta_solo_la_parte_con_el_vial(tmp_path: Path) -> None:
    document = _pub_doc()
    long_part = [(-3.38, 40.1000), (-3.3780, 40.1010)]
    other_part = [(-3.3700, 40.1000), (-3.3680, 40.1010)]
    feature = document["features"][0]
    feature["geometry"] = {"type": "MultiLineString", "coordinates": [long_part, other_part]}
    ways = {"track": [parallel(other_part, 3.0)]}
    result = _assessor(FakeRoads(ways)).assess(_file(tmp_path, document))
    found = _by_id(result)[ID_A]
    assert found.length_m == pytest.approx(2 * 203.0, rel=0.02)
    assert found.fraction == pytest.approx(0.5, abs=0.02)  # solo una de las dos partes


def test_ca3_sin_cache_nunca_no_con_datos_parciales(tmp_path: Path) -> None:
    ways = {"track": [parallel(TRAMO_A, 5.0)]}
    result = _assessor(FakeRoads(ways, missing=("service",))).assess(_file(tmp_path))
    assert result.osm is None
    assert {(s.status, s.reason) for s in result.stretches} == {("sin_datos", "sin_cache")}


def test_ca3_sin_limite_sin_linea_y_fuera_de_caja(tmp_path: Path) -> None:
    result = _assessor(FakeRoads({}), FakeBoundaries(usable=False)).assess(_file(tmp_path))
    assert {s.reason for s in result.stretches} == {"sin_limite"} and result.osm is None

    document = _pub_doc()
    document["features"][1]["geometry"]["coordinates"] = [[-3.37, 40.1], [-3.37, 40.1]]
    result = _assessor(FakeRoads({})).assess(_file(tmp_path / "linea", document))
    stretch = _by_id(result)[ID_B]
    assert (stretch.status, stretch.reason, stretch.length_m) == ("sin_datos", "sin_linea", 0.0)
    assert _by_id(result)[ID_A].status == "no"

    # límite diminuto y sin margen: la caja del tramo ampliada 10 m no cabe en la descargada
    tight = FakeRoads({}, pad_m=-1000.0)
    result = _assessor(tight).assess(_file(tmp_path / "caja"))
    assert {s.reason for s in result.stretches} == {"fuera_de_caja"}


def test_huellas_por_tramo_y_de_la_coleccion(tmp_path: Path) -> None:
    result = _assessor(FakeRoads({})).assess(_file(tmp_path))
    assert len(result.collection_fingerprint) == 64
    assert len({s.fingerprint for s in result.stretches}) == len(result.stretches)


class _Store:
    def __init__(self) -> None:
        self.written: list[tuple[int, date]] = []

    def write(self, assessments, computed_on):  # type: ignore[no-untyped-def]
        self.written.append((len(assessments), computed_on))
        return len(assessments)


def test_record_escribe_con_la_fecha_inyectada_y_no_escribe_sin_indicios(tmp_path: Path) -> None:
    root = tmp_path / "pub"
    write_published(root)
    store = _Store()
    use_case = RecordOsmRoadOverlapsUseCase(
        PublishedIndicioFileReader(root), _assessor(FakeRoads({})), store, lambda: D1
    )
    outcomes = use_case.execute([INE, "28999"])
    assert [o.outcome for o in outcomes] == ["evaluado", "sin_indicios"]
    assert store.written == [(1, D1)]
    assert outcomes[0].warning is None


def test_record_avisa_si_falta_cache_y_si_falta_limite(tmp_path: Path) -> None:
    root = tmp_path / "pub"
    write_published(root)
    cases = [
        (FakeRoads({}, missing=("track",)), FakeBoundaries(), "sin_cache"),
        (FakeRoads({}), FakeBoundaries(usable=False), "límite"),
    ]
    for roads, boundaries, expected in cases:
        use_case = RecordOsmRoadOverlapsUseCase(
            PublishedIndicioFileReader(root), _assessor(roads, boundaries), _Store(), lambda: D1
        )
        warning = use_case.execute([INE])[0].warning
        assert warning is not None and expected in warning


def test_lineas_de_ejemplo_estan_en_la_region() -> None:
    x, y = metric(TRAMO_A)[0]
    assert REGION[0] < x < REGION[2] and REGION[1] < y < REGION[3]
    assert lonlat([(x, y)])[0] == pytest.approx(TRAMO_A[0])

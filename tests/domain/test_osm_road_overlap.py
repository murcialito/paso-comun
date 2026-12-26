from datetime import date

import pytest

from parcel_intel.domain.osm_road import OSM_ROAD_CLASSES, OsmRoad
from parcel_intel.domain.osm_road_overlap import (
    InvalidRoadOverlapError,
    OsmRoadsSummary,
    RoadDownloadRef,
    RoadIndex,
    RoadOverlapAssessment,
    StretchRoadOverlap,
    bbox_within,
    classify_stretch,
    count_stretches,
    dominant_road_class,
    is_road_overlap,
    no_data_stretch,
)
from parcel_intel.domain.street_directory_citation import LineProximity

H = "a" * 64


def _near(*per_target: float, any_target: float | None = None) -> LineProximity:
    return LineProximity(per_target, sum(per_target) if any_target is None else any_target)


def test_bordes_inclusivos() -> None:
    assert is_road_overlap(0.5, 50.0)
    assert not is_road_overlap(0.49, 500.0)
    assert not is_road_overlap(0.9, 49.9)


def test_clasifica_vial_con_clase_dominante_y_empate_por_orden() -> None:
    stretch = classify_stretch("t", H, 100.0, _near(20.0, 40.0), ["service", "track"], True)
    assert (stretch.status, stretch.dominant_class, stretch.near_m) == ("vial", "track", 60.0)
    assert stretch.fraction == pytest.approx(0.6) and stretch.high_confidence
    tie = classify_stretch("t", H, 100.0, _near(30.0, 30.0), ["track", "trunk"], False)
    assert tie.dominant_class == "trunk"  # empate: la primera de OSM_ROAD_CLASSES
    assert dominant_road_class([0.0, 0.0], ["track", "trunk"]) is None


def test_no_con_fraccion_y_metros_y_recorta_a_la_longitud() -> None:
    stretch = classify_stretch("t", H, 200.0, _near(20.0), ["track"])
    assert (stretch.status, stretch.near_m, stretch.dominant_class) == ("no", 20.0, None)
    clipped = classify_stretch("t", H, 100.0, _near(100.004), ["track"])
    assert clipped.near_m == 100.0 and clipped.fraction == 1.0


def test_union_cuenta_una_vez() -> None:
    # dos clases que se pisan: la suma por clase (80) supera la unión (50)
    near = _near(40.0, 40.0, any_target=50.0)
    stretch = classify_stretch("t", H, 100.0, near, ["track", "service"])
    assert stretch.near_m == 50.0 and stretch.status == "vial"


def test_sin_linea_y_validaciones() -> None:
    stretch = classify_stretch("t", H, 0.0, _near(), [])
    assert (stretch.status, stretch.reason, stretch.length_m) == ("sin_datos", "sin_linea", 0.0)
    with pytest.raises(ValueError, match="una medida por clase"):
        classify_stretch("t", H, 10.0, _near(1.0), [])
    with pytest.raises(ValueError, match="negativa"):
        classify_stretch("t", H, 10.0, _near(-1.0), ["track"])
    with pytest.raises(InvalidRoadOverlapError):
        StretchRoadOverlap("t", H, "no", "sin_cache", 1.0, 0.0, 0.0, None)
    with pytest.raises(InvalidRoadOverlapError):
        StretchRoadOverlap("t", "x", "no", None, 1.0, 0.0, 0.0, None)


def test_recuento_siempre_con_todas_las_claves() -> None:
    items = [
        classify_stretch("a", H, 100.0, _near(90.0), ["track"], True),
        classify_stretch("b", H, 100.0, _near(90.0), ["service"], False),
        classify_stretch("c", H, 100.0, _near(1.0), ["track"]),
        no_data_stretch("d", H, "sin_cache", 10.0),
    ]
    counts = count_stretches(items)
    assert (counts.vial, counts.vial_high, counts.no, counts.no_data) == (2, 1, 1, 1)
    assert tuple(counts.by_class) == OSM_ROAD_CLASSES and counts.by_class["track"] == 1
    assert counts.by_reason == {
        "sin_cache": 1, "sin_limite": 0, "sin_linea": 0, "fuera_de_caja": 0,
    }  # fmt: skip
    assessment = RoadOverlapAssessment("28043", H, None, tuple(items))
    assert assessment.counts() == counts
    with pytest.raises(InvalidRoadOverlapError):
        RoadOverlapAssessment("2804", H, None, ())


def test_resumen_de_descargas_exige_las_nueve_clases_en_orden() -> None:
    refs = tuple(RoadDownloadRef(c, H, "u", date(2026, 12, 25)) for c in OSM_ROAD_CLASSES)
    assert OsmRoadsSummary("2026-12-25T10:00:00Z", refs).downloads == refs
    with pytest.raises(InvalidRoadOverlapError):
        OsmRoadsSummary("2026-12-25T10:00:00Z", refs[:-1])
    with pytest.raises(InvalidRoadOverlapError):
        RoadDownloadRef("track", "zz", "u", date(2026, 12, 25))


def test_indice_agrupa_por_clase_en_orden_y_filtra_por_caja() -> None:
    roads = [
        OsmRoad("track", ((0.0, 0.0), (100.0, 0.0))),
        OsmRoad("primary", ((0.0, 5.0), (100.0, 5.0))),
        OsmRoad("service", ((5000.0, 5000.0), (5100.0, 5000.0))),
    ]
    index = RoadIndex(roads)
    assert len(index) == 3
    classes, targets = index.near((10.0, 0.0, 20.0, 0.0), 10.0)
    assert classes == ("primary", "track")
    assert [len(t.lines) for t in targets] == [1, 1] and targets[0].srid == 25830
    assert index.near((9000.0, 0.0, 9001.0, 1.0), 10.0) == ((), ())


def test_bbox_within_incluye_bordes() -> None:
    assert bbox_within((0.0, 0.0, 1.0, 1.0), (0.0, 0.0, 1.0, 1.0))
    assert not bbox_within((0.0, 0.0, 1.1, 1.0), (0.0, 0.0, 1.0, 1.0))

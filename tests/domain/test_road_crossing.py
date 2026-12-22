"""Dominio de isletas y cruces cortos con la red asfaltada (historia #850)."""

import math

from parcel_intel.domain.geometry import PolygonPart
from parcel_intel.domain.road_crossing import (
    RoadSegmentIndex,
    island_radius_buckets,
    road_islands,
    short_crossing,
    stretch_road_crossing,
)


def _circle(radius: float, n: int = 96) -> PolygonPart:
    pts = [
        (radius * math.cos(2 * math.pi * i / n), radius * math.sin(2 * math.pi * i / n))
        for i in range(n)
    ]
    return PolygonPart((*pts, pts[0]))


def _rect(w: float, h: float) -> PolygonPart:
    return PolygonPart(((0, 0), (w, 0), (w, h), (0, h), (0, 0)))


def test_isletas_por_radio_y_compacidad() -> None:
    islands = road_islands([_circle(24), _circle(70), _rect(200, 20), _rect(40, 40)])
    assert [round(i.radius_m) for i in islands] == [24, 23]
    assert islands[0].compactness > 0.99


def test_reparto_por_radio() -> None:
    islands = road_islands([_circle(10), _circle(30), _circle(50), _circle(59.9)])
    assert island_radius_buckets(islands) == (("0-20", 1), ("20-40", 1), ("40-60", 2))


def test_indice_devuelve_el_segmento_mas_cercano() -> None:
    index = RoadSegmentIndex.from_lines([((0.0, 0.0), (200.0, 0.0)), ((0.0, 8.0), (200.0, 8.0))])
    found = index.nearest((100.0, 3.0), 10.0)
    assert found is not None and found[0] == 3.0
    assert index.nearest((100.0, 30.0), 10.0) is None


def test_cruce_corto_perpendicular_y_paralelo() -> None:
    index = RoadSegmentIndex.from_lines([((-100.0, 0.0), (100.0, 0.0))])
    assert short_crossing(((0.0, -9.0), (0.0, 9.0)), index)
    assert not short_crossing(((-15.0, 5.0), (15.0, 5.0)), index)
    assert not short_crossing(((0.0, -9.0), (0.0, 12.0)), index)
    assert not short_crossing(((0.0, -5.0), (0.0, 5.0), (0.0, -5.0)), index)  # cuerda nula
    assert not short_crossing(((0.0, 0.0), (0.0, 0.0)), index)  # longitud 0
    assert not short_crossing(((0.0, -20.0), (0.0, 21.0)), index)  # más de 40 m


def test_intervalos_se_redondean_y_se_descartan_vacios() -> None:
    s = stretch_road_crossing("a", 0, 10.0, [(1.234, 5.678), (6.0, 6.001)], False)
    assert s.island == ((1.23, 5.68),)

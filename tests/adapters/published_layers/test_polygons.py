"""Polígonos publicados válidos (historia #224, ADR 0067). Datos SINTÉTICOS en EPSG:25830."""

from typing import Any

import pytest
from shapely.geometry import shape

from parcel_intel.adapters.published_layers import PublishedLayerError
from parcel_intel.adapters.published_layers.geometry import shape_to_geojson
from parcel_intel.adapters.published_layers.polygons import valid_polygon_geojson
from parcel_intel.domain.geometry import Geometry

X, Y = 455_000.0, 4_436_000.0
LABEL = "montes_utilidad_publica/28043 feature '900'"


def _square(dx: float = 0.0) -> tuple[tuple[float, float], ...]:
    return ((X + dx, Y), (X + dx + 20, Y), (X + dx + 20, Y + 20), (X + dx, Y + 20), (X + dx, Y))


# Rectángulo de 100 × 10 m con una muesca de 1-2 cm junto al borde: válido en metros,
# se cruza al redondear a 6 decimales (el mismo caso que CA6).
SLIVER = (
    (X, Y),
    (X + 100, Y),
    (X + 100, Y + 10),
    (X, Y + 10),
    (X, Y + 0.02),
    (X + 99, Y + 0.01),
    (X, Y),
)
SPECK = ((X, Y), (X + 0.01, Y), (X + 0.01, Y + 0.01), (X, Y))


def test_valido_sale_igual_que_shape_to_geojson() -> None:
    geometry = Geometry((_square(), _square(100)), 25830)

    published, repaired = valid_polygon_geojson(geometry, LABEL)

    assert not repaired
    assert published == shape_to_geojson(geometry, LABEL)


def test_repara_lo_que_el_redondeo_invalida_de_forma_determinista() -> None:
    geometry = Geometry((SLIVER,), 25830)
    assert not shape(shape_to_geojson(geometry, LABEL)).is_valid

    first, repaired = valid_polygon_geojson(geometry, LABEL)
    second, _ = valid_polygon_geojson(geometry, LABEL)

    assert repaired
    assert first == second
    published = shape(first)
    assert published.is_valid and published.area > 0
    coordinates: Any = first["coordinates"]
    polygons = [coordinates] if first["type"] == "Polygon" else coordinates
    for polygon in polygons:
        assert len(polygon) == 1  # sin huecos
        ring = polygon[0]
        assert ring[0] == ring[-1]
        assert all(round(v, 6) == v for position in ring for v in position)


def test_repara_solo_la_parte_invalida_y_conserva_las_demas() -> None:
    published, repaired = valid_polygon_geojson(Geometry((SLIVER, _square(300)), 25830), LABEL)

    assert repaired
    assert published["type"] == "MultiPolygon"
    assert len(published["coordinates"]) >= 2  # type: ignore[arg-type]
    assert shape(published).is_valid


def test_degenerado_tras_redondear_falla_con_capa_municipio_e_id() -> None:
    with pytest.raises(PublishedLayerError, match="montes_utilidad_publica/28043 feature '900'"):
        valid_polygon_geojson(Geometry((SPECK,), 25830), LABEL)

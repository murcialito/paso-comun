"""Historia #877: aligerar los ficheros publicados de camino actual y de contexto."""

import json
from pathlib import Path

import pytest
from shapely.geometry import shape

from parcel_intel.adapters.published_layers import GeoJsonPublishedLayerSink
from parcel_intel.adapters.published_layers.polygons import drop_repeated_vertices
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry
from tests.adapters.published_layers.test_published_layers import (
    X,
    Y,
    _publication,
    _trail,
)

pytestmark = pytest.mark.acceptance


def _publish(tmp_path: Path, layer_id: str) -> tuple[dict, dict]:  # type: ignore[type-arg]
    geometry = (
        Geometry(rings=(((X, Y), (X + 20, Y), (X + 20, Y + 20), (X, Y + 20)),), srid=25830)
        if layer_id == "vias_pecuarias"
        else MultiLineGeometry(lines=(((X, Y), (X + 50, Y + 5)),), srid=25830)
    )
    trail = _trail(geometry)
    GeoJsonPublishedLayerSink(tmp_path, "https://example.invalid/repo").publish(
        [_publication(layer_id, (trail,))]
    )
    data = json.loads((tmp_path / layer_id / "28997.geojson").read_text())
    side = json.loads((tmp_path / layer_id / "28997.geojson.procedencia.json").read_text())
    return data, side


def test_ca1_camino_actual_sin_procedencia_por_rasgo(tmp_path: Path) -> None:
    """CA1. La procedencia completa por rasgo se omite en camino_actual; sigue completa en
    las propiedades de la colección y en `.procedencia.json`."""
    data, side = _publish(tmp_path, "camino_actual")
    assert "procedencia" not in data["features"][0]["properties"]
    assert set(data["features"][0]["properties"]) == {"nombre", "tipo", "fecha_dato"}
    assert data["properties"]["procedencia"]["fuente"]
    assert side["fuente"]


def test_ca2_vertices_consecutivos_identicos_sin_perdida() -> None:
    """CA2. Se eliminan solo los vértices consecutivos idénticos: misma figura."""
    ring = [[0.0, 0.0], [0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [1.0, 1.0], [0.0, 1.0], [0.0, 0.0]]
    geometry: dict[str, object] = {
        "type": "Polygon",
        "coordinates": [ring, [[0.2, 0.2], [0.4, 0.2], [0.4, 0.4], [0.2, 0.2]]],
    }
    out = drop_repeated_vertices(geometry)
    before, after = shape(geometry), shape(out)
    assert after.area == pytest.approx(before.area)
    assert after.length == pytest.approx(before.length)
    assert {tuple(p) for p in out["coordinates"][0]} == {tuple(p) for p in ring}  # type: ignore[index]
    assert len(out["coordinates"][0]) == 5  # type: ignore[index]


def test_ca3_vias_pecuarias_conserva_procedencia_por_rasgo(tmp_path: Path) -> None:
    """CA3. Ningún fichero de vias_pecuarias cambia: sigue llevando procedencia por rasgo."""
    data, _ = _publish(tmp_path, "vias_pecuarias")
    assert "procedencia" in data["features"][0]["properties"]


def test_ca4_aviso_y_atribucion_de_coleccion_intactos(tmp_path: Path) -> None:
    """CA4. Atribuciones, `aviso` y `.procedencia.json` de cada capa sin cambios."""
    data, _ = _publish(tmp_path, "camino_actual")
    assert data["properties"]["atribucion"]
    assert data["properties"]["aviso"]

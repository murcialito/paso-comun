import json
from datetime import date
from pathlib import Path

from parcel_intel.adapters.road_layer_files.street_directory_writer import (
    FEATURE_PROPERTIES,
    GeoJsonStreetRoadLayerWriter,
    street_road_layer_to_geojson_text,
)
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.road_name import RoadCriterion
from parcel_intel.domain.street_directory import (
    MunicipalStreetRoadLayer,
    StreetDirectoryRoad,
    StreetRoad,
)

PROV = Provenance(
    source="callejero_madrid",
    url="https://idem.comunidad.madrid/x.zip",
    retrieved_at=date(2026, 12, 5),
    license="CC BY 4.0 Comunidad de Madrid",
    redistribution=Redistribution.INTERNAL_ONLY,
)
IGN = Provenance(source="ign", url="https://ign", retrieved_at=date(2026, 11, 26))
BOUNDARY = MunicipalBoundary(
    "28043",
    "Colmenar de Oreja",
    Geometry(rings=(((0.0, 0.0), (1.0, 0.0), (1.0, 1.0)),), srid=25830),
    IGN,
)
LINE = MultiLineGeometry(lines=(((0.123, 1.987), (10.004, 1.0)),), srid=25830)


def layer(*roads: StreetRoad) -> MunicipalStreetRoadLayer:
    return MunicipalStreetRoadLayer(
        municipality=BOUNDARY,
        roads=roads,
        provenance=PROV,
        source_sha256="f" * 64,
        data_date="2026-01-28T15:00:00Z",
        municipality_road_count=3,
        discarded_outside=1,
        degenerate_parts=0,
    )


def road(cdvial: str, type_code: str, criterion: RoadCriterion) -> StreetRoad:
    source = StreetDirectoryRoad(cdvial, type_code, "Cañada Morena", "28043", LINE)
    return StreetRoad(source=source, criterion=criterion, geometry=LINE, length_m=9.9)


def test_feature_multilinestring_y_lista_blanca() -> None:
    data = json.loads(
        street_road_layer_to_geojson_text(
            layer(road("04300005", "Cñada", RoadCriterion.TYPE_AND_NAME))
        )
    )
    (feature,) = data["features"]
    assert feature["id"] == "28043-04300005"
    assert feature["geometry"] == {
        "type": "MultiLineString",
        "coordinates": [[[0.12, 1.99], [10.0, 1.0]]],
    }
    assert set(feature["properties"]) == FEATURE_PROPERTIES
    assert feature["properties"]["tipo_via"] == "Cañada"
    assert feature["properties"]["criterio"] == "tipo_y_nombre"
    summary = data["properties"]["resumen"]
    assert summary["por_criterio"] == {"tipo": 0, "nombre": 0, "tipo_y_nombre": 1}
    assert summary["descartados_fuera_del_termino"] == 1
    assert data["properties"]["limite"]["fuente"] == "ign"
    assert data["properties"]["metodo"]["id"] == "callejero_caminos@1"
    assert data["properties"]["procedencia"]["redistribucion"] == "solo_uso_interno"


def test_capa_vacia_con_procedencia_y_escritura_atomica(tmp_path: Path) -> None:
    path = GeoJsonStreetRoadLayerWriter(tmp_path).write(layer())
    assert path == tmp_path / "28043.geojson"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["features"] == []
    assert data["properties"]["procedencia"]["sha256"] == "f" * 64
    assert data["properties"]["resumen"]["caminos"] == 0
    assert "fecha_generacion" not in path.read_text(encoding="utf-8")
    assert [p.name for p in tmp_path.iterdir()] == ["28043.geojson"]
    assert path.read_text(encoding="utf-8") == street_road_layer_to_geojson_text(layer())

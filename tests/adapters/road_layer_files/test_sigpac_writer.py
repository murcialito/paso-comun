import json
from datetime import date
from pathlib import Path

from parcel_intel.adapters.road_layer_files.sigpac_writer import (
    GeoJsonSigpacLayerWriter,
    layer_to_geojson_text,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.sigpac_enclosure import (
    EnclosurePart,
    MunicipalSigpacEnclosures,
    SigpacDiscard,
    SigpacDiscardReason,
    SigpacEnclosure,
)

SQUARE = ((0.004, 0.0), (0.0, 10.0), (10.0, 10.0), (10.0, 0.0), (0.004, 0.0))
HOLE = ((2.0, 2.0), (4.0, 2.0), (4.0, 4.0), (2.0, 2.0))
PROVENANCE = Provenance(
    source="sigpac",
    url="https://idem.comunidad.madrid/x.zip",
    retrieved_at=date(2026, 11, 29),
    license="L",
    redistribution=Redistribution.INTERNAL_ONLY,
)


def layer() -> MunicipalSigpacEnclosures:
    return MunicipalSigpacEnclosures(
        ine_code="28043",
        name="COLMENAR DE OREJA",
        enclosures=(
            SigpacEnclosure(1, "TA", (EnclosurePart(SQUARE, (HOLE,)),), 25830),
            SigpacEnclosure(3, "OV", (EnclosurePart(SQUARE), EnclosurePart(SQUARE)), 25830, True),
        ),
        discarded=(SigpacDiscard(2, SigpacDiscardReason.NULL_SHAPE),),
        provenance=PROVENANCE,
        source_sha256="a" * 64,
        data_date="2025-12-15T15:00:00Z",
    )


def test_formato_comun_con_huecos_y_multipoligono() -> None:
    document = json.loads(layer_to_geojson_text(layer()))
    assert document["crs"]["properties"]["name"] == "urn:ogc:def:crs:EPSG::25830"
    first, second = document["features"]
    assert first["id"] == "28043-1" and second["id"] == "28043-3"
    assert first["geometry"] == {
        "type": "Polygon",
        "coordinates": [
            [[0.0, 0.0], [0.0, 10.0], [10.0, 10.0], [10.0, 0.0], [0.0, 0.0]],
            [[2.0, 2.0], [4.0, 2.0], [4.0, 4.0], [2.0, 2.0]],
        ],
    }
    assert second["geometry"]["type"] == "MultiPolygon"
    assert len(second["geometry"]["coordinates"]) == 2
    assert second["properties"] == {"uso_sigpac": "OV", "reparado": True}
    procedencia = document["properties"]["procedencia"]
    assert procedencia["sha256"] == "a" * 64 and procedencia["redistribucion"] == "solo_uso_interno"
    assert document["properties"]["resumen"] == {
        "recintos": 2,
        "reparados": 1,
        "con_huecos": 1,
        "uso_vacio": 0,
        "usos_desconocidos": {},
        "descartados": {"geometria_vacia": 1},
        "registros_descartados": [{"registro": 2, "motivo": "geometria_vacia"}],
    }


def test_determinista_y_sin_fecha_de_generacion(tmp_path: Path) -> None:
    text = layer_to_geojson_text(layer())
    assert text == layer_to_geojson_text(layer())
    assert "generad" not in text
    path = GeoJsonSigpacLayerWriter(tmp_path / "sigpac").write(layer())
    assert path == tmp_path / "sigpac" / "28043.geojson"
    assert path.read_text(encoding="utf-8") == text
    assert [p.name for p in path.parent.iterdir()] == ["28043.geojson"]

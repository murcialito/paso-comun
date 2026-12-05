"""Lector de los indicios publicados (historia #563)."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.ports.errors import PublishedIndicioFileError
from tests.fixtures.backoffice_indicios.generar import ID_A, ID_C, INE, write_published


def test_lee_la_coleccion_y_las_features_en_orden(tmp_path: Path) -> None:
    write_published(tmp_path)
    file = PublishedIndicioFileReader(tmp_path).read(INE)
    assert file is not None
    assert file.format == "indicios_por_tramo@1"
    assert file.municipality_name == "Colmenar de Oreja"
    assert file.notice and file.attribution and file.provenance["licencia"] == "CC BY 4.0"
    assert file.features[0].identifier == ID_A and file.features[2].identifier == ID_C
    assert file.features[0].geometry is not None


def test_sin_fichero_devuelve_none(tmp_path: Path) -> None:
    assert PublishedIndicioFileReader(tmp_path).read(INE) is None


@pytest.mark.parametrize(
    "content",
    ["no es json", "[]", '{"type": "Otro", "features": []}', '{"type": "FeatureCollection"}'],
)
def test_ilegible_falla_con_motivo_fijo(tmp_path: Path, content: str) -> None:
    layer = tmp_path / "discrepancias"
    layer.mkdir()
    (layer / f"{INE}.geojson").write_text(content, encoding="utf-8")
    with pytest.raises(PublishedIndicioFileError) as error:
        PublishedIndicioFileReader(tmp_path).read(INE)
    assert "no es" in str(error.value)


def test_municipio_distinto_falla(tmp_path: Path) -> None:
    write_published(tmp_path)
    layer = tmp_path / "discrepancias"
    document = json.loads((layer / f"{INE}.geojson").read_text(encoding="utf-8"))
    document["properties"]["municipio"] = "28001"
    (layer / f"{INE}.geojson").write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(PublishedIndicioFileError, match="otro municipio"):
        PublishedIndicioFileReader(tmp_path).read(INE)


def test_formato_anterior_se_lee_sin_formato(tmp_path: Path) -> None:
    layer = tmp_path / "discrepancias"
    layer.mkdir()
    document = {
        "type": "FeatureCollection",
        "properties": {"municipio": INE},
        "features": [],
    }
    (layer / f"{INE}.geojson").write_text(json.dumps(document), encoding="utf-8")
    file = PublishedIndicioFileReader(tmp_path).read(INE)
    assert file is not None and file.format is None

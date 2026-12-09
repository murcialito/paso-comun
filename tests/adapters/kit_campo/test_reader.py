import json
import shutil
from pathlib import Path

import pytest

from parcel_intel.adapters.kit_campo import PublishedLayerFileReader
from parcel_intel.ports.kit_campo import PublishedLayerFileError

FIXTURES = Path(__file__).parent.parent.parent / "fixtures" / "kit_campo" / "datos"


def test_lee_capa_publicada_con_su_procedencia() -> None:
    file = PublishedLayerFileReader(FIXTURES).read("discrepancias", "28043")
    assert file is not None
    assert len(file.features) == 2
    assert len(file.attribution) == 2
    assert file.features[0].geometry.lines and file.features[1].geometry.polygons


def test_capa_no_publicada_es_none() -> None:
    assert PublishedLayerFileReader(FIXTURES).read("candidatos", "28043") is None


def test_fichero_sin_procedencia_falla(tmp_path: Path) -> None:
    shutil.copytree(FIXTURES, tmp_path / "d")
    (tmp_path / "d/discrepancias/28043.geojson.procedencia.json").unlink()
    with pytest.raises(PublishedLayerFileError, match="falta"):
        PublishedLayerFileReader(tmp_path / "d").read("discrepancias", "28043")


def test_geometria_no_admitida_falla(tmp_path: Path) -> None:
    shutil.copytree(FIXTURES, tmp_path / "d")
    path = tmp_path / "d/vias_pecuarias/28043.geojson"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["features"][0]["geometry"] = {"type": "Point", "coordinates": [-3.5, 40.0]}
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(PublishedLayerFileError, match="no admitido"):
        PublishedLayerFileReader(tmp_path / "d").read("vias_pecuarias", "28043")


def test_json_corrupto_falla(tmp_path: Path) -> None:
    shutil.copytree(FIXTURES, tmp_path / "d")
    (tmp_path / "d/vias_pecuarias/28043.geojson").write_text("{", encoding="utf-8")
    with pytest.raises(PublishedLayerFileError):
        PublishedLayerFileReader(tmp_path / "d").read("vias_pecuarias", "28043")


def _write_empty(root: Path, attribution: object) -> None:
    layer = root / "discrepancias"
    layer.mkdir(parents=True)
    (layer / "28043.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": []}), encoding="utf-8"
    )
    sidecar = {
        "capa": "discrepancias",
        "municipio": "28043",
        "fuente": "x",
        "licencia": "y",
        "atribucion": attribution,
        "aviso": "z",
    }
    (layer / "28043.geojson.procedencia.json").write_text(json.dumps(sidecar), encoding="utf-8")


def test_coleccion_vacia_sin_atribucion_se_lee(tmp_path: Path) -> None:
    """#416: si se retira todo, la colección vacía no cita a nadie."""
    _write_empty(tmp_path, [])
    read = PublishedLayerFileReader(tmp_path).read("discrepancias", "28043")
    assert read is not None and read.features == () and read.attribution == ()


def test_atribucion_vacia_con_features_falla(tmp_path: Path) -> None:
    _write_empty(tmp_path, [])
    path = tmp_path / "discrepancias" / "28043.geojson"
    feature = {
        "type": "Feature",
        "id": "a",
        "properties": {},
        "geometry": {"type": "Point", "coordinates": [-3.4, 40.1]},
    }
    path.write_text(json.dumps({"type": "FeatureCollection", "features": [feature]}), "utf-8")
    with pytest.raises(PublishedLayerFileError):
        PublishedLayerFileReader(tmp_path).read("discrepancias", "28043")

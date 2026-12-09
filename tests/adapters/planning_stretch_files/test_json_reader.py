"""Lector del informe interno de planeamiento por trozo y sha256 de la capa (historia #416)."""

import hashlib
import json
from pathlib import Path

import pytest

from parcel_intel.adapters.planning_stretch_files import JsonPlanningStretchWriter
from parcel_intel.adapters.planning_stretch_files.json_reader import JsonPlanningStretchReader
from parcel_intel.adapters.planning_stretch_files.layer_digest import FilePlanningLayerDigest
from parcel_intel.domain.planning_stretch import (
    PlanningContextCategory,
    stretch_planning,
    stretch_planning_unavailable,
)
from parcel_intel.ports.errors import PlanningStretchFileUnreadableError
from tests.adapters.planning_stretch_files.test_json_writer import ID1, _report


def test_ida_y_vuelta_con_el_escritor(tmp_path: Path) -> None:
    report = _report()
    JsonPlanningStretchWriter(tmp_path).write(report)
    read = JsonPlanningStretchReader(tmp_path).get_report("28043")
    assert read is not None
    assert read.layer_sha256 == report.layer_sha256
    assert read.layer_provenance == report.layer_provenance
    assert [s.predominant for s in read.stretches] == [
        PlanningContextCategory.SUELO_URBANO,
        PlanningContextCategory.PARCELACION_CATALOGADA,
    ]
    assert read.stretches[0].length_m == 10.0


def test_sin_datos_y_sin_fichero(tmp_path: Path) -> None:
    report = _report()
    unavailable = type(report)(
        **{
            **report.__dict__,
            "stretches": (stretch_planning_unavailable(ID1, 0, 3.0, "sin capa"),),
        }
    )
    JsonPlanningStretchWriter(tmp_path).write(unavailable)
    read = JsonPlanningStretchReader(tmp_path).get_report("28043")
    assert read is not None and read.stretches[0].status == "sin_datos"
    assert JsonPlanningStretchReader(tmp_path).get_report("28045") is None


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(extra=1),
        lambda d: d["trozos"][0].update(predominante="otra"),
        lambda d: d["trozos"][0]["metros"].pop("suelo_urbano"),
        lambda d: d["capa_planeamiento"].update(sha256="nohex"),
        lambda d: d["trozos"][0].update(infraestructura=[[1.0]]),  # #706
        lambda d: d["trozos"][0].update(infraestructura=[[5.0, 1.0]]),
        lambda d: d["trozos"][0].update(infraestructura=[[0.0, 9.0]]),  # > no_urbanizable
        lambda d: d["trozos"][0].pop("infraestructura"),  # @2 sin la señal
        lambda d: d["reglas"].pop("infraestructura"),
    ],
)
def test_fuera_de_forma_falla(tmp_path: Path, change: object) -> None:
    JsonPlanningStretchWriter(tmp_path).write(_report())
    path = tmp_path / "28043.json"
    document = json.loads(path.read_text("utf-8"))
    change(document)  # type: ignore[operator]
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(PlanningStretchFileUnreadableError) as error:
        JsonPlanningStretchReader(tmp_path).get_report("28043")
    assert ID1 not in str(error.value)


def test_digest_de_los_bytes_de_la_capa(tmp_path: Path) -> None:
    digest = FilePlanningLayerDigest(tmp_path)
    assert digest.sha256("28043") is None
    (tmp_path / "28043.geojson").write_bytes(b'{"type": "FeatureCollection"}')
    assert digest.sha256("28043") == hashlib.sha256(b'{"type": "FeatureCollection"}').hexdigest()


def test_ida_y_vuelta_de_la_infraestructura(tmp_path: Path) -> None:
    """#706: intervalos y recuento de polígonos de infraestructuras."""
    report = _report()
    crossed = type(report)(
        **{
            **report.__dict__,
            "layer_infrastructure_polygon_count": 2,
            "stretches": (
                stretch_planning(
                    ID1, 0, 100.0, {PlanningContextCategory.NO_URBANIZABLE: 100.0}, [(1.0, 30.0)]
                ),
            ),
        }
    )
    JsonPlanningStretchWriter(tmp_path).write(crossed)
    read = JsonPlanningStretchReader(tmp_path).get_report("28043")
    assert read is not None
    assert read.stretches[0].infrastructure == ((1.0, 30.0),)
    assert read.layer_infrastructure_polygon_count == 2


def test_fichero_del_metodo_anterior_se_lee(tmp_path: Path) -> None:
    """#706 (CA9): un fichero `@1` sin los campos nuevos se lee (lo rechaza el dominio por su
    método), no es ilegible."""
    JsonPlanningStretchWriter(tmp_path).write(_report())
    path = tmp_path / "28043.json"
    document = json.loads(path.read_text("utf-8"))
    document["metodo"] = "planeamiento_trozo@1"
    del document["reglas"]["infraestructura"]
    del document["capa_planeamiento"]["poligonos_infraestructura"]
    for key in ("trozos_con_infraestructura", "metros_infraestructura"):
        del document["resumen"][key]
    for item in document["indicios"]:
        del item["metros_infraestructura"]
    for item in document["trozos"]:
        del item["infraestructura"]
    path.write_text(json.dumps(document), encoding="utf-8")
    read = JsonPlanningStretchReader(tmp_path).get_report("28043")
    assert read is not None and read.method == "planeamiento_trozo@1"
    assert all(s.infrastructure == () for s in read.stretches)

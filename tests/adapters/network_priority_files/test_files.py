"""Fichero interno de prioridad de red (historia #212): escritura, lectura y rechazo."""

import json
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.network_priority_files import (
    JsonNetworkPriorityReader,
    JsonNetworkPriorityWriter,
    report_to_json_text,
)
from parcel_intel.domain.cut_method import CUT_METHOD
from parcel_intel.domain.network_priority import (
    NETWORK_PRIORITY_METHOD,
    MunicipalNetworkPriorityReport,
    NetworkLayerSummary,
    build_network_graph,
    network_priority,
    no_data_priority,
)
from parcel_intel.ports.errors import NetworkPriorityFileError
from tests import network_priority_support as s
from tests.trail_factories import make_provenance

_FORBIDDEN_KEYS = {"nombre", "titular", "propietario", "parcela", "referencia"}


def _calculated() -> MunicipalNetworkPriorityReport:
    graph = build_network_graph(s.e2_trails(), s.boundary())
    priorities = (
        network_priority(graph, s.candidate(s.vp1_stretch(), candidate_id="0000000000000001")),
        network_priority(graph, s.e5_candidate(candidate_id="0000000000000002")),
    )
    return MunicipalNetworkPriorityReport(
        municipality_code=s.CODE,
        method=NETWORK_PRIORITY_METHOD,
        candidates_method=CUT_METHOD,
        status="calculada",
        reason=None,
        layers=(
            NetworkLayerSummary(s.IGN, 2, make_provenance(s.IGN)),
            NetworkLayerSummary(s.VIA, 1, make_provenance(s.VIA)),
        ),
        boundary_provenance=s.BOUNDARY_PROVENANCE,
        priorities=priorities,
    )


def _no_data() -> MunicipalNetworkPriorityReport:
    reason = "sin capa de camino actual: sin fichero derivado"
    return MunicipalNetworkPriorityReport(
        municipality_code=s.CODE,
        method=NETWORK_PRIORITY_METHOD,
        candidates_method=CUT_METHOD,
        status="sin_datos",
        reason=reason,
        layers=(NetworkLayerSummary(s.VIA, 1, make_provenance(s.VIA)),),
        boundary_provenance=None,
        priorities=(no_data_priority(s.candidate(s.vp1_stretch()), reason),),
    )


@pytest.mark.parametrize("build", [_calculated, _no_data])
def test_ida_y_vuelta_y_mismos_bytes(tmp_path: Path, build: Any) -> None:
    report = build()
    JsonNetworkPriorityWriter(tmp_path).write(report)
    path = tmp_path / f"{s.CODE}.json"
    first = path.read_bytes()
    read = JsonNetworkPriorityReader(tmp_path).get_report(s.CODE)
    assert read == report
    assert read is not None
    JsonNetworkPriorityWriter(tmp_path).write(read)
    assert path.read_bytes() == first
    assert first.endswith(b"\n")
    assert [p.name for p in tmp_path.iterdir()] == [f"{s.CODE}.json"]  # sin temporales


def test_formato_y_claves(tmp_path: Path) -> None:
    document = json.loads(report_to_json_text(_calculated()))
    assert list(document) == [
        "tipo",
        "crs",
        "municipio",
        "metodo",
        "metodo_candidatos",
        "estado",
        "motivo",
        "pesos",
        "capas",
        "procedencia_limite",
        "prioridades",
    ]
    assert document["tipo"] == "prioridad_red_interna"
    assert document["crs"] == "EPSG:25830"
    assert document["metodo"] == "prioridad_red/1"
    assert document["pesos"] == {"une_partes": 2, "fondo_de_saco": 1}
    first = document["prioridades"][0]
    assert first["resultado"] == "une_partes" and first["puntuacion"] == 3
    assert first["partes_aisladas"][0]["nodos"] == [[52.5, -0.91]]

    def keys(value: object) -> set[str]:
        if isinstance(value, dict):
            return set(value) | {k for v in value.values() for k in keys(v)}
        if isinstance(value, list):
            return {k for v in value for k in keys(v)}
        return set()

    assert not keys(document) & _FORBIDDEN_KEYS


def test_sin_fichero_devuelve_none(tmp_path: Path) -> None:
    assert JsonNetworkPriorityReader(tmp_path).get_report(s.CODE) is None


def test_codigo_no_valido(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        JsonNetworkPriorityReader(tmp_path).get_report("../x")


def _write_document(tmp_path: Path, document: object) -> None:
    (tmp_path / f"{s.CODE}.json").write_text(json.dumps(document), encoding="utf-8")


def _mutated(**changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(report_to_json_text(_calculated()))
    document.update(changes)
    return document


def test_json_ilegible(tmp_path: Path) -> None:
    (tmp_path / f"{s.CODE}.json").write_text("{roto", encoding="utf-8")
    with pytest.raises(NetworkPriorityFileError, match="JSON ilegible"):
        JsonNetworkPriorityReader(tmp_path).get_report(s.CODE)


@pytest.mark.parametrize(
    ("document", "message"),
    [
        (_mutated(crs="EPSG:4326"), "CRS"),
        (_mutated(pesos={"une_partes": 3, "fondo_de_saco": 1}), "pesos"),
        (_mutated(extra=1), "extra"),
        (_mutated(tipo="otro"), "tipo"),
        (_mutated(municipio="2804"), "municipio"),
    ],
)
def test_forma_no_valida(tmp_path: Path, document: object, message: str) -> None:
    _write_document(tmp_path, document)
    with pytest.raises(NetworkPriorityFileError, match=message):
        JsonNetworkPriorityReader(tmp_path).get_report(s.CODE)


def test_clave_de_titularidad_se_rechaza(tmp_path: Path) -> None:
    document = _mutated()
    document["prioridades"][0]["titular"] = "x"
    _write_document(tmp_path, document)
    with pytest.raises(NetworkPriorityFileError):
        JsonNetworkPriorityReader(tmp_path).get_report(s.CODE)


def test_fuente_fuera_de_la_red_se_rechaza(tmp_path: Path) -> None:
    document = _mutated()
    document["prioridades"][0]["partes_aisladas"][0]["tramos"][0]["fuente"] = "catastro_vt"
    _write_document(tmp_path, document)
    with pytest.raises(NetworkPriorityFileError):
        JsonNetworkPriorityReader(tmp_path).get_report(s.CODE)


def test_informe_incoherente_se_rechaza(tmp_path: Path) -> None:
    document = _mutated()
    document["prioridades"][0]["puntuacion"] = 7
    _write_document(tmp_path, document)
    with pytest.raises(NetworkPriorityFileError, match="incoherente"):
        JsonNetworkPriorityReader(tmp_path).get_report(s.CODE)

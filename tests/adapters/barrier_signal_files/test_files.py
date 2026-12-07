"""Escritor y lector del fichero interno de `barrera_osm` (historia #644)."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.barrier_signal_files import (
    JsonBarrierSignalReader,
    JsonBarrierSignalWriter,
    read_report,
    report_to_json_text,
)
from parcel_intel.domain.barrier_signal import (
    BARRIER_SIGNAL_METHOD,
    MunicipalBarrierReport,
    no_data_reading,
    read_barriers,
)
from parcel_intel.ports.errors import BarrierSignalFileError
from tests import barrier_signal_support as s

STRETCH = s.line((1000.0, 0.0), (1200.0, 0.0))


def _report() -> MunicipalBarrierReport:
    downloads = s.downloads([s.barrier("gate", (1100.0, 4.0)), s.barrier("fence", (1100.0, 18.0))])
    with_barrier = read_barriers(s.candidate(STRETCH, candidate_id="a" * 16), 0.0, downloads)
    no_data = no_data_reading(
        s.candidate(STRETCH, candidate_id="b" * 16), "sin caché de OSM de gate"
    )
    return MunicipalBarrierReport(
        municipality_code=s.CODE,
        method=BARRIER_SIGNAL_METHOD,
        readings=(with_barrier, no_data),
        provenance=tuple(d.provenance for d in downloads.values()),
    )


def test_escribe_solo_la_lista_blanca_sin_geometria_ni_ids() -> None:
    document = json.loads(report_to_json_text(_report()))
    assert list(document) == [
        "formato",
        "metodo",
        "municipio",
        "umbrales",
        "redistribucion",
        "procedencia",
        "candidatos",
    ]
    assert document["formato"] == "barreras_osm@1"
    assert document["metodo"] == "barrera_osm@1"
    assert document["redistribucion"] == "solo_uso_interno"
    assert document["umbrales"]["umbral_validado"] is False
    first = document["candidatos"][0]
    assert list(first) == [
        "candidate_id",
        "estado",
        "motivo",
        "confianza",
        "confianza_base",
        "confianza_revision",
        "peso",
        "barreras",
    ]
    assert first["barreras"] == [
        {"tipo": "gate", "distancia_m": 4.0},
        {"tipo": "fence", "distancia_m": 18.0},
    ]
    assert first["confianza_revision"] == 0.498
    text = report_to_json_text(_report())
    for forbidden in ("1100.0", "coordinates", "geometry", '"id"', "tags"):
        assert forbidden not in text


def test_reproducible_byte_a_byte_y_atomico(tmp_path: Path) -> None:
    writer = JsonBarrierSignalWriter(tmp_path / "salida")
    writer.write(_report())
    first = (tmp_path / "salida" / f"{s.CODE}.json").read_bytes()
    writer.write(_report())
    assert (tmp_path / "salida" / f"{s.CODE}.json").read_bytes() == first
    assert first.endswith(b"\n")
    assert [p.name for p in (tmp_path / "salida").iterdir()] == [f"{s.CODE}.json"]


def test_lee_lo_que_escribio(tmp_path: Path) -> None:
    JsonBarrierSignalWriter(tmp_path).write(_report())
    assert JsonBarrierSignalReader(tmp_path).get_report(s.CODE) == _report()


def test_sin_fichero_es_none(tmp_path: Path) -> None:
    assert JsonBarrierSignalReader(tmp_path).get_report(s.CODE) is None


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.update(formato="otro@1"),
        lambda d: d.update(redistribucion="publicable"),
        lambda d: d["candidatos"][0].update(geometria=[[1, 2]]),
        lambda d: d["candidatos"][0].update(estado="raro"),
        lambda d: d["candidatos"][0]["barreras"].append({"tipo": "tower", "distancia_m": 1.0}),
        lambda d: d["candidatos"][0]["barreras"].append(
            {"tipo": "gate", "distancia_m": 1.0, "id": 5}
        ),
        lambda d: d.update(municipio="abc"),
    ],
)
def test_lector_rechaza_formas_invalidas(tmp_path: Path, mutate) -> None:  # type: ignore[no-untyped-def]
    JsonBarrierSignalWriter(tmp_path).write(_report())
    path = tmp_path / f"{s.CODE}.json"
    document = json.loads(path.read_text())
    mutate(document)
    path.write_text(json.dumps(document))
    with pytest.raises(BarrierSignalFileError):
        read_report(path)


def test_lector_rechaza_json_roto(tmp_path: Path) -> None:
    path = tmp_path / f"{s.CODE}.json"
    path.write_text("{no es json")
    with pytest.raises(BarrierSignalFileError):
        JsonBarrierSignalReader(tmp_path).get_report(s.CODE)

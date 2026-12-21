"""Escritor de la colección revisable interna (#870, ADR 0153)."""

from pathlib import Path

import pytest

from parcel_intel.adapters.published_layers.revisable_writer import GeoJsonRevisableIndicioWriter
from parcel_intel.ports.errors import RevisableIndicioWriteError


def test_escribe_el_texto_tal_cual_y_lo_borra(tmp_path: Path) -> None:
    writer = GeoJsonRevisableIndicioWriter(tmp_path / "revisables")
    writer.write("28043", '{"a":1}\n')
    path = tmp_path / "revisables" / "28043.geojson"
    assert path.read_bytes() == b'{"a":1}\n'
    writer.write("28043", "otro")
    assert path.read_text() == "otro"
    assert [p.name for p in path.parent.iterdir()] == ["28043.geojson"]
    writer.remove("28043")
    writer.remove("28043")  # idempotente
    assert not path.exists()


def test_un_codigo_que_no_es_ine_se_rechaza_sin_escribir(tmp_path: Path) -> None:
    writer = GeoJsonRevisableIndicioWriter(tmp_path / "revisables")
    with pytest.raises(RevisableIndicioWriteError):
        writer.write("../x", "t")
    with pytest.raises(RevisableIndicioWriteError):
        writer.remove("abc")
    assert not (tmp_path / "revisables").exists()


def test_un_fallo_de_disco_da_un_error_de_texto_fijo(tmp_path: Path) -> None:
    blocker = tmp_path / "es_un_fichero"
    blocker.write_text("x")
    writer = GeoJsonRevisableIndicioWriter(blocker / "dentro")
    with pytest.raises(RevisableIndicioWriteError) as error:
        writer.write("28043", "t")
    assert str(blocker) not in str(error.value)

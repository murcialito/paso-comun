"""Escritor del mapa de traslados de tanda — historia #1043, ADR 0175."""

import json
import os
from pathlib import Path

import pytest

from parcel_intel.adapters.tanda_transfer_files import FileTandaTransferSink
from parcel_intel.ports.errors import TandaTransferFileError


def test_escribe_el_fichero_compacto_y_devuelve_la_ruta_relativa(tmp_path: Path) -> None:
    (tmp_path / "28900").mkdir()
    relative = FileTandaTransferSink(tmp_path).write("28900", {"b": 1, "a": [2]})
    assert relative == "28900/traslados_tanda.json"
    text = (tmp_path / relative).read_text(encoding="utf-8")
    assert text == '{"a":[2],"b":1}\n'
    assert sorted(p.name for p in (tmp_path / "28900").iterdir()) == ["traslados_tanda.json"]


def test_sobrescribe_de_forma_atomica(tmp_path: Path) -> None:
    (tmp_path / "28900").mkdir()
    sink = FileTandaTransferSink(tmp_path)
    sink.write("28900", {"v": 1})
    sink.write("28900", {"v": 2})
    assert json.loads((tmp_path / "28900/traslados_tanda.json").read_text()) == {"v": 2}


def test_sin_directorio_del_municipio_falla_con_mensaje_fijo_y_no_lo_crea(tmp_path: Path) -> None:
    with pytest.raises(TandaTransferFileError) as raised:
        FileTandaTransferSink(tmp_path).write("28900", {})
    assert str(tmp_path) not in str(raised.value)
    assert not (tmp_path / "28900").exists()


def test_codigo_no_valido_no_escribe(tmp_path: Path) -> None:
    with pytest.raises(TandaTransferFileError):
        FileTandaTransferSink(tmp_path).write("../x", {})


def test_fallo_de_escritura_no_deja_temporales(tmp_path: Path) -> None:
    directory = tmp_path / "28900"
    directory.mkdir()
    directory.chmod(0o500)
    try:
        if os.access(directory, os.W_OK):
            pytest.skip("el sistema de ficheros permite escribir en un directorio de solo lectura")
        with pytest.raises(TandaTransferFileError) as raised:
            FileTandaTransferSink(tmp_path).write("28900", {})
        assert str(tmp_path) not in str(raised.value)
    finally:
        directory.chmod(0o700)
    assert list(directory.iterdir()) == []

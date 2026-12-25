"""Pruebas de `LocalRawSourceDirectory` (historia #981) sobre lotes sintéticos en `tmp_path`."""

import os
from pathlib import Path

import pytest

from parcel_intel.adapters.private_data.raw_source_directory import LocalRawSourceDirectory
from parcel_intel.domain.raw_source import RAW_SOURCES, lot_problems
from tests.raw_source_support import (
    PARCELA_FIELDS,
    dbf_bytes,
    fit_lot,
    write_provenance,
    write_split,
    zip_bytes,
)

SHAPEFILE = RAW_SOURCES["catastro_shapefile"]


def test_lote_apto_lee_las_tablas_de_un_zip_de_dos_niveles(tmp_path: Path) -> None:
    fit_lot(tmp_path)
    directory = LocalRawSourceDirectory(tmp_path)
    assert directory.lots(SHAPEFILE) == ("lote_a",)
    result = directory.inspect(SHAPEFILE, "lote_a")
    assert len(result.tables) == 1
    assert result.tables[0].path == "outer.zip!/UA/inner.zip!/28/PARCELA.dbf"
    assert result.tables[0].fields == tuple(PARCELA_FIELDS)
    assert lot_problems(SHAPEFILE, result) == ()


def test_oculto_y_enlace(tmp_path: Path) -> None:
    lot = fit_lot(tmp_path)
    (lot / ".DS_Store").write_bytes(b"x")
    os.symlink(lot / "capa.prj", lot / "enlace.prj")
    result = LocalRawSourceDirectory(tmp_path).inspect(SHAPEFILE, "lote_a")
    assert result.hidden == 1
    assert result.symlinks == ("enlace.prj",)


def test_juego_de_volumenes_sin_zip_unido(tmp_path: Path) -> None:
    lot = fit_lot(tmp_path)
    write_split(lot, "juego", {"a.dbf": dbf_bytes(PARCELA_FIELDS)})
    result = LocalRawSourceDirectory(tmp_path).inspect(SHAPEFILE, "lote_a")
    assert [(s.path, s.covered) for s in result.split_sets] == [("juego.zip", False)]
    (lot / "unido.zip").write_bytes(zip_bytes({"a.dbf": dbf_bytes(PARCELA_FIELDS)}))
    result = LocalRawSourceDirectory(tmp_path).inspect(SHAPEFILE, "lote_a")
    assert result.split_sets[0].covered


def test_nombre_de_lote_y_lote_inexistente(tmp_path: Path) -> None:
    fit_lot(tmp_path)
    directory = LocalRawSourceDirectory(tmp_path)
    with pytest.raises(ValueError):
        directory.inspect(SHAPEFILE, "../x")
    with pytest.raises(ValueError):
        directory.inspect(SHAPEFILE, "otro")
    assert LocalRawSourceDirectory(tmp_path / "no").lots(SHAPEFILE) == ()


def test_procedencia_ilegible(tmp_path: Path) -> None:
    lot = fit_lot(tmp_path)
    (lot / "procedencia.json").write_text("{no es json")
    result = LocalRawSourceDirectory(tmp_path).inspect(SHAPEFILE, "lote_a")
    assert "procedencia.json" in result.unreadable
    write_provenance(lot)

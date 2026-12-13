"""Tests del empaquetado reproducible (historia #652)."""

import os
import tarfile
from pathlib import Path

from parcel_intel.adapters.private_data.package_archive import ReproducibleTarArchiver


def _populate(directory: Path) -> None:
    directory.mkdir()
    (directory / "b.json").write_text("{}", encoding="utf-8")
    (directory / "a.json").write_text('{"x": 1}', encoding="utf-8")
    (directory / "enlace.json").symlink_to(directory / "a.json")
    (directory / "subdir").mkdir()
    (directory / "subdir" / "c.json").write_text("{}", encoding="utf-8")


def test_solo_ficheros_regulares_ordenados_y_sin_metadatos(tmp_path: Path) -> None:
    source = tmp_path / "origen"
    _populate(source)
    target = tmp_path / "t.tar.gz"
    sha, size = ReproducibleTarArchiver().archive(source, target)
    assert size == target.stat().st_size and len(sha) == 64
    with tarfile.open(target) as archive:
        assert [m.name for m in archive.getmembers()] == ["a.json", "b.json"]


def test_distinta_hora_de_modificacion_da_los_mismos_bytes(tmp_path: Path) -> None:
    source = tmp_path / "origen"
    _populate(source)
    first = tmp_path / "1.tar.gz"
    ReproducibleTarArchiver().archive(source, first)
    os.utime(source / "a.json", (1_000_000_000, 1_000_000_000))
    second = tmp_path / "2.tar.gz"
    ReproducibleTarArchiver().archive(source, second)
    assert first.read_bytes() == second.read_bytes()


def test_subcarpetas_con_ruta_relativa_ordenada(tmp_path: Path) -> None:
    """Historia #776: los paquetes de franjas llevan una subcarpeta por señal."""
    root = tmp_path / "28043"
    (root / "senal_b").mkdir(parents=True)
    (root / "senal_a").mkdir()
    (root / "indice.json").write_text("{}", encoding="utf-8")
    (root / "senal_b" / "1.json").write_text("{}", encoding="utf-8")
    (root / "senal_a" / "2.json").write_text("{}", encoding="utf-8")
    target = tmp_path / "a.tar.gz"
    ReproducibleTarArchiver(recursive=True).archive(root, target)
    with tarfile.open(target, "r:gz") as archive:
        assert archive.getnames() == ["indice.json", "senal_a/2.json", "senal_b/1.json"]

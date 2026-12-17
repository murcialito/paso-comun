"""Adapters `FilePublishedTree` y `FilePublicationInputSource` (historia #831)."""

import hashlib
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.published_tree import FilePublicationInputSource, FilePublishedTree
from parcel_intel.domain.republication import (
    PublicationInputError,
    PublicationInputManifest,
    PublishedChange,
    required_input_members,
)
from tests.fixtures.publicacion_entrada.generar import INE, write_derived


def build_entry(root: Path) -> list[str]:
    base = root / INE
    write_derived(base, optional=False)
    members = sorted(required_input_members(INE))
    entries = tuple(
        (m, hashlib.sha256((base / m).read_bytes()).hexdigest(), (base / m).stat().st_size)
        for m in members
    )
    manifest = PublicationInputManifest(INE, "c" * 40, date(2026, 12, 1), entries, "d" * 64)
    (base / "manifiesto.json").write_bytes(manifest.to_json())
    return members


def test_lee_y_escribe_todo_o_nada_y_borra(tmp_path: Path) -> None:
    tree = FilePublishedTree(tmp_path)
    assert tree.read("a/b.json") is None
    tree.write([PublishedChange("a/b.json", None, b"1"), PublishedChange("c.json", None, b"2")])
    assert tree.read("a/b.json") == b"1"
    tree.write([PublishedChange("a/b.json", b"1", None)])
    assert tree.read("a/b.json") is None and tree.read("c.json") == b"2"
    assert not list(tmp_path.rglob("*.tmp"))
    with pytest.raises(OSError):
        tree.write([PublishedChange("../fuera.json", None, b"x")])
    assert not (tmp_path.parent / "fuera.json").exists()


def test_entrada_completa_ausente_y_sin_un_miembro(tmp_path: Path) -> None:
    source = FilePublicationInputSource(tmp_path)
    assert source.manifest(INE) is None
    members = build_entry(tmp_path)
    assert source.missing_members(INE) == ()
    for member in members:
        path = tmp_path / INE / member
        data = path.read_bytes()
        path.unlink()
        assert source.missing_members(INE) == (member,)
        path.write_bytes(data + b" ")
        assert source.missing_members(INE) == (member,)
        path.write_bytes(data)
    (tmp_path / INE / "manifiesto.json").write_text("no es json")
    with pytest.raises(PublicationInputError):
        source.manifest(INE)

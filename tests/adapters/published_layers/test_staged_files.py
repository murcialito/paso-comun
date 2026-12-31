"""Ficheros preparados en temporales y colocados después (historia #1156)."""

import tempfile
from pathlib import Path

import pytest

from parcel_intel.adapters.published_layers import staged_files


def test_coloca_todos_y_no_deja_temporales(tmp_path: Path) -> None:
    staged = staged_files.stage(tmp_path, (("uno", "a.json"), ("dos", "b.json")), 7)
    assert sorted(p.suffix for p in tmp_path.iterdir()) == [".tmp", ".tmp"]
    assert staged.commit() == 7
    assert {p.name: p.read_text(encoding="utf-8") for p in tmp_path.iterdir()} == {
        "a.json": "uno",
        "b.json": "dos",
    }
    staged.discard()  # ya colocados: no hace nada
    assert len(list(tmp_path.iterdir())) == 2


def test_si_falla_un_temporal_borra_los_escritos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a.json").write_text("antes", encoding="utf-8")
    real = tempfile.mkstemp
    calls = 0

    def mkstemp(dir: Path, suffix: str) -> tuple[int, str]:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("disco lleno")
        return real(dir=dir, suffix=suffix)

    monkeypatch.setattr(tempfile, "mkstemp", mkstemp)
    with pytest.raises(OSError, match="disco lleno"):
        staged_files.stage(tmp_path, (("uno", "a.json"), ("dos", "b.json")), None)
    assert [p.name for p in tmp_path.iterdir()] == ["a.json"]
    assert (tmp_path / "a.json").read_text(encoding="utf-8") == "antes"

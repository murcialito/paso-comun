"""Tests de `read_head_commit` (historia #652) sobre un repo git temporal."""

import re
import subprocess
from pathlib import Path

import pytest

from parcel_intel.adapters.git import GitHeadError, read_head_commit


def _git(directory: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(directory), "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
        check=True,
        capture_output=True,
    )


def test_devuelve_los_40_hex_de_head(tmp_path: Path) -> None:
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "uno")
    assert re.fullmatch(r"[0-9a-f]{40}", read_head_commit(tmp_path))


def test_fuera_de_un_repo_falla_con_texto_fijo(tmp_path: Path) -> None:
    with pytest.raises(GitHeadError) as raised:
        read_head_commit(tmp_path / "no_existe")
    assert str(raised.value) == "no se pudo leer el commit actual del repo"

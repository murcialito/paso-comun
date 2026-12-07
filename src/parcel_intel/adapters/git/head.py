"""Commit actual del repo público (historia #652): `git rev-parse HEAD`, sin shell."""

import re
import subprocess
from pathlib import Path

HEAD_TIMEOUT_S = 30.0
_COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")


class GitHeadError(Exception):
    """No se pudo leer el commit actual. El mensaje es fijo."""

    def __init__(self) -> None:
        super().__init__("no se pudo leer el commit actual del repo")


def read_head_commit(repo_dir: Path) -> str:
    """Los 40 hex de `HEAD` en `repo_dir`; `GitHeadError` si no es un repo o la salida no es
    un commit."""
    try:
        completed = subprocess.run(
            ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=HEAD_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise GitHeadError() from None
    text = completed.stdout.decode("utf-8", errors="replace").strip()
    if completed.returncode != 0 or not _COMMIT_RE.fullmatch(text):
        raise GitHeadError()
    return text

"""Estado de git para `pasada-publicacion` (historia #1096). Sin shell; la salida de error se
captura y nunca entra en un mensaje."""

import subprocess
from collections.abc import Sequence
from pathlib import Path

from parcel_intel.ports.errors import GitWorkspaceError

FETCH_TIMEOUT_S = 120.0
QUERY_TIMEOUT_S = 30.0


class SubprocessGitWorkspace:
    def __init__(self, repo_dir: Path) -> None:
        self._repo = repo_dir

    def _git(self, *args: str, timeout: float = QUERY_TIMEOUT_S) -> str:
        try:
            completed = subprocess.run(
                ["git", "-C", str(self._repo), *args],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=timeout,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise GitWorkspaceError() from None
        if completed.returncode != 0:
            raise GitWorkspaceError()
        return completed.stdout.decode("utf-8", errors="replace")

    def fetch(self) -> None:
        self._git("fetch", "--quiet", "origin", "main", timeout=FETCH_TIMEOUT_S)

    def current_branch(self) -> str:
        return self._git("rev-parse", "--abbrev-ref", "HEAD").strip()

    def head_commit(self) -> str:
        return self._git("rev-parse", "HEAD").strip()

    def remote_main_commit(self) -> str:
        return self._git("rev-parse", "refs/remotes/origin/main").strip()

    def pending_changes(self, paths: Sequence[str]) -> tuple[str, ...]:
        output = self._git(
            "status",
            "--porcelain",
            "-z",
            "--no-renames",
            "--untracked-files=all",
            "--",
            *paths,
        )
        return tuple(entry[3:] for entry in output.split("\0") if entry)

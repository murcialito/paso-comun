"""Lanza el workflow `republicar-decisiones` del repo privado con el `gh` del usuario (historia
#1096, ADR 0146). Sin shell; la salida de error no entra en ningún mensaje."""

import subprocess

from parcel_intel.adapters.private_data.gh_store import (
    API_TIMEOUT_S,
    GH,
    CommandRunner,
    run_command,
)

WORKFLOW = "republicar-decisiones.yml"


class GhCliRepublicationLauncher:
    def __init__(self, repo: str, runner: CommandRunner = run_command) -> None:
        self._args = [GH, "workflow", "run", WORKFLOW, "-R", repo, "-f", "forzar=true"]
        self._runner = runner
        self.command = " ".join(self._args)

    def launch(self) -> bool:
        try:
            result = self._runner(self._args, timeout=API_TIMEOUT_S, stdout=None)
        except (OSError, subprocess.TimeoutExpired):
            return False
        return result.returncode == 0

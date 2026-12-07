"""Publicador de datos privados sobre el CLI `gh` del usuario (historia #652, diseño de #649).

Sigue el patrón de `gh_store.py` (historia #295): sin shell, heredando el entorno tal cual
(`gh` usa su propia sesión) y con la salida de error capturada siempre. Esa salida solo sirve
para clasificar el fallo y nunca entra en un mensaje: los errores de port llevan textos fijos.

Orden de una publicación: release en borrador, adjunto, comprobación de tamaño y publicar.
Nunca sobrescribe ni borra: si la etiqueta ya existe, falla.
"""

import base64
import json
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote

from parcel_intel.adapters.private_data.gh_store import (
    API_TIMEOUT_S,
    GH,
    NO_ACCESS_MARKERS,
    CommandResult,
    CommandRunner,
    run_command,
)
from parcel_intel.ports.errors import PrivateDataStoreError, PrivateDataUnavailable

UPLOAD_TIMEOUT_S = 1800.0
NOT_FOUND_MARKER = "HTTP 404"
RELEASE_NOT_FOUND_MARKER = "release not found"
BRANCH = "main"


class GhCliPrivateDataPublisher:
    def __init__(
        self,
        repo: str,
        runner: CommandRunner = run_command,
        which: Callable[[str], str | None] = shutil.which,
    ) -> None:
        self._repo = repo
        self._runner = runner
        self._which = which

    def _run(self, args: list[str], *, timeout: float, reason: str) -> CommandResult:
        if self._which(GH) is None:
            raise PrivateDataUnavailable()
        try:
            result = self._runner(args, timeout=timeout, stdout=None)
        except subprocess.TimeoutExpired:
            raise PrivateDataStoreError(f"tiempo agotado: {reason}") from None
        except OSError:
            raise PrivateDataUnavailable() from None
        return result

    @staticmethod
    def _errors(result: CommandResult) -> str:
        return result.stderr.decode("utf-8", errors="replace")

    def _contents(self, path: str) -> str:
        return f"repos/{self._repo}/contents/{quote(path, safe='/')}"

    # --- catálogo ------------------------------------------------------------------

    def catalog_blob(self, source: str) -> tuple[bytes, str] | None:
        result = self._run(
            [GH, "api", "--method", "GET", self._contents(f"catalogo/{source}.json")],
            timeout=API_TIMEOUT_S,
            reason="al leer el catálogo",
        )
        if result.returncode != 0:
            errors = self._errors(result)
            if NOT_FOUND_MARKER in errors and self._repo_reachable():
                return None
            if any(marker in errors for marker in NO_ACCESS_MARKERS):
                raise PrivateDataUnavailable()
            raise PrivateDataStoreError("no se pudo leer el catálogo")
        try:
            document = json.loads(result.stdout.decode("utf-8"))
            blob = document["sha"]
            content = base64.b64decode(document["content"], validate=False)
        except (UnicodeDecodeError, ValueError, KeyError, TypeError):
            raise PrivateDataStoreError("respuesta del catálogo ilegible") from None
        if not isinstance(blob, str) or not blob:
            raise PrivateDataStoreError("respuesta del catálogo ilegible")
        return content, blob

    def _repo_reachable(self) -> bool:
        result = self._run(
            [GH, "api", "--method", "GET", f"repos/{self._repo}"],
            timeout=API_TIMEOUT_S,
            reason="al comprobar el acceso",
        )
        return result.returncode == 0

    # --- release -------------------------------------------------------------------

    def publish_release_asset(self, tag: str, asset_name: str, payload: Path) -> None:
        if payload.name != asset_name or not payload.is_file():
            raise PrivateDataStoreError("el adjunto no es el fichero indicado")
        self._require_free_tag(tag)
        self._step(
            [GH, "release", "create", tag, "--repo", self._repo, "--draft", "--title", tag]
            + ["--notes", ""],
            "no se pudo crear la release",
        )
        self._step(
            [GH, "release", "upload", tag, str(payload), "--repo", self._repo],
            "no se pudo subir el adjunto",
        )
        self._check_asset_size(tag, asset_name, payload.stat().st_size)
        self._step(
            [GH, "release", "edit", tag, "--repo", self._repo, "--draft=false"],
            "no se pudo publicar la release",
        )

    def _step(self, args: list[str], failure: str) -> None:
        result = self._run(args, timeout=UPLOAD_TIMEOUT_S, reason=failure)
        if result.returncode != 0:
            raise PrivateDataStoreError(failure)

    def _require_free_tag(self, tag: str) -> None:
        result = self._run(
            [GH, "release", "view", tag, "--repo", self._repo],
            timeout=API_TIMEOUT_S,
            reason="al comprobar la etiqueta",
        )
        if result.returncode == 0:
            raise PrivateDataStoreError("la etiqueta de la release ya existe")
        errors = self._errors(result)
        if RELEASE_NOT_FOUND_MARKER in errors.lower():
            return
        if any(marker in errors for marker in NO_ACCESS_MARKERS if marker != NOT_FOUND_MARKER):
            raise PrivateDataUnavailable()
        raise PrivateDataStoreError("no se pudo comprobar la etiqueta de la release")

    def _check_asset_size(self, tag: str, asset_name: str, size: int) -> None:
        result = self._run(
            [GH, "release", "view", tag, "--repo", self._repo, "--json", "assets"],
            timeout=API_TIMEOUT_S,
            reason="al comprobar el adjunto",
        )
        if result.returncode != 0:
            raise PrivateDataStoreError("no se pudo comprobar el adjunto")
        try:
            assets = json.loads(result.stdout.decode("utf-8"))["assets"]
            sizes = [item["size"] for item in assets if item["name"] == asset_name]
        except (UnicodeDecodeError, ValueError, KeyError, TypeError):
            raise PrivateDataStoreError("no se pudo comprobar el adjunto") from None
        if sizes != [size]:
            raise PrivateDataStoreError("el adjunto subido no tiene el tamaño esperado")

    # --- ficheros ------------------------------------------------------------------

    def commit_file(
        self, path: str, content: bytes, expected_blob: str | None, message: str
    ) -> None:
        args = [GH, "api", "-X", "PUT", self._contents(path)]
        args += ["-f", f"message={message}", "-f", f"branch={BRANCH}"]
        args += ["-f", f"content={base64.b64encode(content).decode('ascii')}"]
        if expected_blob is not None:
            args += ["-f", f"sha={expected_blob}"]
        result = self._run(args, timeout=API_TIMEOUT_S, reason="al escribir un fichero")
        if result.returncode != 0:
            errors = self._errors(result)
            if any(marker in errors for marker in ("HTTP 401", "gh auth login")):
                raise PrivateDataUnavailable()
            raise PrivateDataStoreError("no se pudo escribir un fichero en el repo privado")

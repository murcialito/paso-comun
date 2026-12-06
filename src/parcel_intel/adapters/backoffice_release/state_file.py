"""Lee el estado del último despliegue del backoffice (historia #651, ADR de #649).

Solo lee: el estado lo escribe el workflow del repo privado, no este comando."""

import json
from collections.abc import Mapping
from pathlib import Path

from parcel_intel.domain.backoffice_release import ReleaseStateError


class JsonReleaseStateFile:
    def __init__(self, path: Path) -> None:
        self._path = path

    def read(self) -> Mapping[str, object] | None:
        if not self._path.exists():
            return None
        try:
            document = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise ReleaseStateError("estado", "no se puede leer como JSON") from error
        if not isinstance(document, dict):
            raise ReleaseStateError("estado", "no es un objeto")
        return document

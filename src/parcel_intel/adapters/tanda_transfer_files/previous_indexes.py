"""Lector de los índices de paquetes de despliegues anteriores — historia #1081, ADR 0179 §4.

`<raíz>/<ine>/<id_entrada>/indice.json`: lo que baja `datos-privados sincronizar --sustituidas`.
Cada índice pasa la barrera de índice de paquetes (`indicio_package_problems`). El mismo
(tramo_id, huella) con dos `indicio` distintos entre índices es un fallo. Solo stdlib y
`domain`; los mensajes son fijos.
"""

import json
import re
from collections.abc import Mapping
from pathlib import Path

from parcel_intel.domain.indicio_package import INDICIO_INDEX_FILE_NAME, indicio_package_problems
from parcel_intel.ports.errors import TandaPreviousIndexError

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
MAX_INDEX_BYTES = 20_000_000


class PreviousIndexFiles:
    """Implementa `TandaPreviousIndexSource` sobre `<raíz>/<ine>/*/indice.json`."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def indicios(self, municipality_code: str) -> Mapping[tuple[str, str], str]:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise TandaPreviousIndexError("código de municipio no válido")
        directory = self._root / municipality_code
        if not directory.is_dir() or directory.is_symlink():
            return {}
        found: dict[tuple[str, str], str] = {}
        for entry in sorted(directory.iterdir()):
            index = entry / INDICIO_INDEX_FILE_NAME
            if not entry.is_dir() or entry.is_symlink() or not index.is_file():
                continue
            for key, indicio in self._read(index, municipality_code).items():
                if found.setdefault(key, indicio) != indicio:
                    raise TandaPreviousIndexError("un tramo tiene dos indicios entre índices")
        return found

    @staticmethod
    def _read(path: Path, municipality_code: str) -> dict[tuple[str, str], str]:
        try:
            if path.is_symlink() or path.stat().st_size > MAX_INDEX_BYTES:
                raise TandaPreviousIndexError("un índice anterior no es legible")
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as error:
            raise TandaPreviousIndexError("un índice anterior no es legible") from error
        if not isinstance(document, dict) or indicio_package_problems(document, "indice"):
            raise TandaPreviousIndexError("un índice anterior no pasa la barrera de índice")
        if document.get("municipio") != municipality_code:
            raise TandaPreviousIndexError("un índice anterior es de otro municipio")
        entries = document.get("indicios")
        assert isinstance(entries, list)  # la barrera lo garantiza
        found: dict[tuple[str, str], str] = {}
        for entry in entries:
            if not isinstance(entry, dict):
                raise TandaPreviousIndexError("un índice anterior no pasa la barrera de índice")
            tramo_id, sha = entry.get("tramo_id"), entry.get("tramo_sha256")
            indicio = entry.get("indicio")
            if not (
                isinstance(tramo_id, str) and isinstance(sha, str) and isinstance(indicio, str)
            ):
                raise TandaPreviousIndexError("un índice anterior no pasa la barrera de índice")
            found[(tramo_id, sha)] = indicio
        return found

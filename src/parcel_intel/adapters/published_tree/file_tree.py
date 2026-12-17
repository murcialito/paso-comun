"""`PublishedTree` sobre `site/datos`: lee bytes y escribe todo o nada (historia #831)."""

import os
import tempfile
from collections.abc import Sequence
from pathlib import Path

from parcel_intel.domain.republication import PublishedChange


class FilePublishedTree:
    def __init__(self, root: Path) -> None:
        self._root = root

    def _path(self, relative_path: str) -> Path:
        parts = Path(relative_path).parts
        if Path(relative_path).is_absolute() or ".." in parts or not parts:
            raise OSError("ruta no válida")
        return self._root / relative_path

    def read(self, relative_path: str) -> bytes | None:
        path = self._path(relative_path)
        return path.read_bytes() if path.is_file() else None

    def write(self, changes: Sequence[PublishedChange]) -> None:
        """Escribe primero todo a temporales del mismo directorio y renombra al final; los
        borrados van los últimos. Un fallo antes de renombrar no deja nada a medias."""
        staged: list[tuple[Path, Path]] = []
        try:
            for change in changes:
                if change.after is None:
                    continue
                target = self._path(change.relative_path)
                target.parent.mkdir(parents=True, exist_ok=True)
                fd, name = tempfile.mkstemp(dir=target.parent, suffix=".tmp")
                with os.fdopen(fd, "wb") as handle:
                    handle.write(change.after)
                staged.append((Path(name), target))
            for temporary, target in staged:
                os.replace(temporary, target)
            staged = []
            for change in changes:
                if change.after is None:
                    self._path(change.relative_path).unlink(missing_ok=True)
        finally:
            for temporary, _ in staged:
                temporary.unlink(missing_ok=True)

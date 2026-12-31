"""Ficheros preparados en temporales y colocados después con `os.replace` (historia #1156).

`stage` escribe cada contenido en un temporal del mismo directorio que su destino; si falla
alguno, borra los que ya escribió y no toca lo publicado. `StagedFiles.commit` coloca todos;
`discard` borra lo que quede sin colocar. Así un comando que publica varios ficheros puede
preparar todos antes de colocar ninguno.
"""

import os
import tempfile
from collections.abc import Sequence
from pathlib import Path


class StagedFiles[T]:
    """Implementa `StagedPublication[T]` sobre temporales ya escritos."""

    def __init__(self, temporaries: Sequence[tuple[Path, Path]], result: T) -> None:
        self._pending = list(temporaries)
        self._result = result

    def commit(self) -> T:
        try:
            while self._pending:
                tmp, target = self._pending[0]
                os.replace(tmp, target)
                self._pending.pop(0)
        finally:
            self.discard()
        return self._result

    def discard(self) -> None:
        for tmp, _ in self._pending:
            tmp.unlink(missing_ok=True)
        self._pending = []


def stage[T](root: Path, contents: Sequence[tuple[str, str]], result: T) -> StagedFiles[T]:
    """Escribe `(texto, nombre)` en temporales de `root`; todos o ninguno."""
    root.mkdir(parents=True, exist_ok=True)
    temporaries: list[tuple[Path, Path]] = []
    try:
        for content, name in contents:
            fd, tmp_name = tempfile.mkstemp(dir=root, suffix=".tmp")
            temporaries.append((Path(tmp_name), root / name))
            with os.fdopen(fd, "wb") as stream:
                stream.write(content.encode("utf-8"))
    except BaseException:
        for written, _ in temporaries:
            written.unlink(missing_ok=True)
        raise
    return StagedFiles(temporaries, result)

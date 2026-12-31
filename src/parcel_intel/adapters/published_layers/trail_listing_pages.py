"""Escribe `site/vias/` de una vez (historia #1132, ADR 0182).

`StaticPageDirectory` es dueño exclusivo de su directorio: escribe todas las páginas en un
directorio hermano temporal y lo cambia por el de antes con dos renombrados, así que si algo
falla no queda nada a medias. Las páginas que ya no salen (un municipio que deja de tener vías)
desaparecen. No se pone a mano ningún otro fichero en ese directorio.
"""

import os
import shutil
from collections.abc import Mapping
from pathlib import Path, PurePosixPath


def _safe(relative: str) -> PurePosixPath:
    path = PurePosixPath(relative)
    if (
        path.is_absolute()
        or not path.parts
        or any(part in {"", ".", ".."} for part in path.parts)
        or path.name != "index.html"
    ):
        raise ValueError("ruta de página no admitida")
    return path


class StaticPageDirectory:
    """Implementa `TrailListingPageSink`."""

    def __init__(self, salida: Path) -> None:
        self._salida = salida

    def replace_all(self, pages: Mapping[str, str]) -> None:
        paths = {relative: _safe(relative) for relative in pages}
        salida = self._salida
        parent = salida.parent
        parent.mkdir(parents=True, exist_ok=True)
        new = parent / f".{salida.name}.nuevo-{os.getpid()}"
        old = parent / f".{salida.name}.viejo-{os.getpid()}"
        for leftover in (new, old):
            if leftover.exists():
                shutil.rmtree(leftover)
        try:
            new.mkdir()
            for relative, content in pages.items():
                target = new.joinpath(*paths[relative].parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content.encode("utf-8"))
            if salida.exists():
                salida.rename(old)
            try:
                new.rename(salida)
            except OSError:
                if old.exists():
                    old.rename(salida)
                raise
        finally:
            if new.exists():
                shutil.rmtree(new)
        if old.exists():
            shutil.rmtree(old)

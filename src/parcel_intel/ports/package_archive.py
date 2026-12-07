"""Port del empaquetado reproducible de los paquetes de un municipio (historia #652)."""

from pathlib import Path
from typing import Protocol


class PackageArchiver(Protocol):
    def archive(self, directory: Path, target: Path) -> tuple[str, int]:
        """Escribe en `target` el `.tar.gz` de los ficheros del directorio y devuelve su
        sha256 (hex) y su tamaño en bytes. Mismo directorio, mismos bytes."""
        ...

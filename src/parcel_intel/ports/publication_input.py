"""Port de lectura local de la entrada de publicación (historia #830, ADR 0146).

Capacidad: saber qué miembros de la entrada de un municipio hay en `data/derived/`, copiarlos
a un directorio de trabajo (espejo de esa carpeta), leer lo publicado en `site/datos` y contar
los ficheros de la caché histórica. Los errores de lectura salen como `OSError`."""

from collections.abc import Mapping
from pathlib import Path
from typing import Protocol


class PublicationInputFiles(Protocol):
    def present_members(self, municipality_code: str) -> tuple[str, ...]:
        """Miembros de `PUBLICATION_INPUT_MEMBERS` que existen como fichero regular."""
        ...

    def copy_members(
        self, municipality_code: str, members: tuple[str, ...], target: Path
    ) -> tuple[tuple[str, str, int], ...]:
        """Copia cada miembro a `target/<ruta>` y devuelve `(ruta, sha256, bytes)` ordenado."""
        ...

    def published_files(self, municipality_code: str) -> Mapping[str, bytes | None]:
        """Los ficheros de `published_paths` de `site/datos`; `None` si no existen."""
        ...

    def historic_file_count(self) -> int:
        """Ficheros regulares de la caché histórica (0 si no existe)."""
        ...

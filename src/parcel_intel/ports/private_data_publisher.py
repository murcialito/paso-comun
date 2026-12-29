"""Port de la subida al repo de datos privados (historia #652, diseño de #649 §1).

Capacidad: publicar un adjunto de release y escribir ficheros en `main` del repo privado.
Nunca sobrescribe ni borra; repetir una escritura igual no falla (historia #1106). Los errores
son `PrivateDataUnavailable` (sin acceso) o `PrivateDataStoreError` (texto fijo del adapter)."""

from pathlib import Path
from typing import Protocol


class PrivateDataPublisher(Protocol):
    def catalog_blob(self, source: str) -> tuple[bytes, str] | None:
        """Bytes y sha de blob de `catalogo/<source>.json`; `None` si no existe."""
        ...

    def publish_release_asset(self, tag: str, asset_name: str, payload: Path) -> None:
        """Crea la release `tag` en borrador, sube el adjunto (`payload.name` es `asset_name`),
        comprueba su tamaño y la publica. Si la etiqueta ya existe con ese único adjunto
        (nombre, tamaño y sha256) no sube nada, y un borrador se completa y publica; con otro
        contenido, `PrivateDataStoreError`: nunca sobrescribe ni borra."""
        ...

    def commit_file(
        self, path: str, content: bytes, expected_blob: str | None, message: str
    ) -> None:
        """Escribe un fichero en `main` del repo privado. `expected_blob` es el sha leído
        (`None` = el fichero no debe existir, salvo que ya tenga estos mismos bytes); si no
        casa, `PrivateDataWriteConflictError`."""
        ...

from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.withdrawn_pieces import MunicipalWithdrawnPieces, StoredWithdrawnPieces


class WithdrawnPiecesSink(Protocol):
    """Capacidad: guardar los trozos retirados por #416 de cada municipio publicado en un
    fichero INTERNO (historia #772, ADR 0136)."""

    def write(self, pieces: Sequence[MunicipalWithdrawnPieces]) -> int:
        """Serializa y valida todos en memoria antes de escribir el primero; devuelve los
        ficheros escritos. Un fallo lanza `WithdrawnPiecesWriteError` (texto fijo)."""
        ...


class WithdrawnPiecesSource(Protocol):
    """Capacidad: leer el fichero interno de trozos retirados de un municipio."""

    def read(self, municipality_code: str) -> StoredWithdrawnPieces | None:
        """`None` si no hay fichero. Uno no legible, de otro formato o de otro municipio lanza
        `WithdrawnPiecesFileError` con un motivo fijo (nunca `None`)."""
        ...

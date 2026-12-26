from typing import Protocol

from parcel_intel.domain.review_transfer import ReviewTransferFile


class ReviewTransferSink(Protocol):
    """Capacidad: escribir una pasada de traslado de revisiones de un municipio y una colección
    (historia #847, ADR 0148). Un fichero nuevo por pasada; nunca se edita uno que ya existe."""

    def write(self, document: ReviewTransferFile) -> str:
        """Devuelve la ruta relativa escrita. Lanza `ReviewTransferFileError` si ya existe."""
        ...

    def exists(self, document: ReviewTransferFile) -> bool:
        """`True` si `write(document)` fallaría por un fichero que ya existe (#1081)."""
        ...

from typing import Protocol

from parcel_intel.domain.indicio_review import IndicioReviewSet


class IndicioReviewSource(Protocol):
    """Capacidad: leer las revisiones humanas de los indicios publicados de un municipio y
    el régimen vigente (historia #565)."""

    def reviews(self, municipality_code: str) -> IndicioReviewSet:
        """Sin directorio de revisiones, `IndicioReviewSet()` (transición). Lanza
        `IndicioReviewFileError` si un fichero no es válido (detalle sin valores)."""
        ...

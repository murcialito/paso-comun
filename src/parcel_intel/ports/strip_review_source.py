from typing import Protocol

from parcel_intel.domain.strip_review import StripReviewSet


class StripReviewSource(Protocol):
    """Capacidad: leer las revisiones humanas de los indicios de franja de un municipio y
    el régimen vigente (historia #534)."""

    def reviews(self, municipality_code: str) -> StripReviewSet:
        """Sin directorio de revisiones, `StripReviewSet()` (transición). Lanza
        `StripReviewFileError` si un fichero no es válido (detalle sin valores)."""
        ...

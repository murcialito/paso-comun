from typing import Protocol

from parcel_intel.domain.withdrawn_strip_review import WithdrawnStripReviewSet


class WithdrawnStripReviewSource(Protocol):
    """Capacidad: leer las decisiones humanas sobre los trozos retirados por #416 de un
    municipio y el régimen vigente (historia #783, ADR 0138). Registro interno: no publica."""

    def reviews(self, municipality_code: str) -> WithdrawnStripReviewSet:
        """Sin directorio `retirados/`, `WithdrawnStripReviewSet()` (transición). Lanza
        `StripReviewFileError` si un fichero no es válido (detalle sin valores)."""
        ...

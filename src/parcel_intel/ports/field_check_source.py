from typing import Protocol

from parcel_intel.domain.field_check import FieldCheckSet


class FieldCheckSource(Protocol):
    """Capacidad: leer las comprobaciones de campo de un municipio, de todas las revisoras
    (historia #655, ADR 0123)."""

    def checks(self, municipality_code: str) -> FieldCheckSet:
        """Sin directorio del municipio, `FieldCheckSet()`. Lanza `FieldCheckFileError` si un
        fichero no es válido (detalle sin valores)."""
        ...

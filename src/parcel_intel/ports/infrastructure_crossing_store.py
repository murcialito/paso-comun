from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.infrastructure_crossing import (
    MunicipalInfrastructureCrossings,
    StoredInfrastructureCrossings,
)


class InfrastructureCrossingSink(Protocol):
    """Capacidad: guardar los cruces con infraestructura de cada municipio publicado en un
    fichero INTERNO (#745, ADR 0131)."""

    def write(self, crossings: Sequence[MunicipalInfrastructureCrossings]) -> int:
        """Serializa y valida todos en memoria antes de escribir el primero; devuelve los
        ficheros escritos. Un fallo de disco lanza `InfrastructureCrossingWriteError` (texto
        fijo)."""
        ...


class InfrastructureCrossingSource(Protocol):
    """Capacidad: leer el fichero interno de cruces de un municipio (#745, ADR 0131)."""

    def read(self, municipality_code: str) -> StoredInfrastructureCrossings | None:
        """`None` si no hay fichero. Uno no legible, de otro formato o de otro municipio lanza
        `InfrastructureCrossingFileError` con un motivo fijo (nunca `None`)."""
        ...

"""Port del estado del último despliegue del backoffice (historia #651, ADR de #649)."""

from collections.abc import Mapping
from typing import Protocol


class ReleaseStateReader(Protocol):
    """Capacidad: leer el estado del despliegue anterior."""

    def read(self) -> Mapping[str, object] | None:
        """El JSON del estado anterior; `None` si el fichero no existe. Un JSON ilegible lanza
        `ReleaseStateError` (texto fijo, sin valores)."""
        ...

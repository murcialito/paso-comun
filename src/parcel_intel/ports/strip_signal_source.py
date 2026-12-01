from typing import Protocol

from parcel_intel.domain.strip_parcel_sources import StripSignalFile


class StripSignalSource(Protocol):
    """Capacidad: leer el fichero interno de una señal de franja de un municipio (#241,
    #443), historia #467."""

    def read(self, municipality_code: str) -> StripSignalFile:
        """`StripSignalUnavailableError` si no hay fichero; `StripSignalFileError` si no es
        válido, es de otro municipio o de otro método (mensaje fijo: sin ruta, ids ni
        valores)."""
        ...

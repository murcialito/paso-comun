from typing import Protocol

from parcel_intel.domain.indicio_stretches import IndicioStretchFile


class IndicioStretchSource(Protocol):
    """Capacidad: leer el informe INTERNO de tramos de indicio de un municipio (#458, #459)."""

    def get_stretches(self, municipality_code: str) -> IndicioStretchFile | None:
        """`None` si no hay fichero. Un fichero ilegible o fuera de forma lanza
        `IndicioStretchFileUnreadableError` (nunca `None`; lección de #128)."""
        ...

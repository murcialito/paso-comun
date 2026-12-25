"""Port de lectura de las descargas crudas manuales (historia #981, ADR 0167). Sin red."""

from typing import Protocol

from parcel_intel.domain.raw_source import LotInspection, RawSource


class RawSourceDirectory(Protocol):
    def lots(self, source: RawSource) -> tuple[str, ...]:
        """Lotes de la fuente ordenados por nombre; `("",)` en una fuente de lote único.
        Vacío si no existe la raíz."""
        ...

    def inspect(self, source: RawSource, lot: str) -> LotInspection:
        """Recorre el lote sin extraer nada a disco. `ValueError` si el nombre del lote no
        es válido o no existe."""
        ...

from typing import Protocol

from parcel_intel.domain.built_zone import MunicipalBuiltZoneReport


class BuiltZoneSource(Protocol):
    """Capacidad: leer el informe INTERNO de zona edificada de un municipio (#414, ADR 0084
    §7). Lo usa la retirada de trozos de `publicar-discrepancias` (historia #416)."""

    def get_report(self, municipality_code: str) -> MunicipalBuiltZoneReport | None:
        """`None` si no hay fichero. Un fichero ilegible o fuera de forma lanza
        `BuiltZoneFileUnreadableError` (nunca `None`; lección de #128)."""
        ...

from typing import Protocol

from parcel_intel.domain.built_zone import MunicipalBuiltZoneReport


class BuiltZoneSink(Protocol):
    """Capacidad: guardar el informe INTERNO de zona edificada de un municipio (historia
    #414). Uso interno: deriva de Catastro y nunca se publica."""

    def write(self, report: MunicipalBuiltZoneReport) -> None: ...

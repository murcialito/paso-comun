from typing import Protocol

from parcel_intel.domain.indicio_stretches import MunicipalIndicioStretchReport


class IndicioStretchSink(Protocol):
    """Capacidad: guardar el informe INTERNO de tramos de indicio de un municipio (#458).
    Uso interno: cuelga del informe interno de discrepancias y nunca se publica."""

    def write(self, report: MunicipalIndicioStretchReport) -> None: ...

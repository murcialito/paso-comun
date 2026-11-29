from typing import Protocol

from parcel_intel.domain.network_priority import MunicipalNetworkPriorityReport


class NetworkPrioritySink(Protocol):
    """Capacidad: guardar el informe INTERNO de prioridad de red de un municipio
    (historia #212, ADR 0064). Nunca se publica."""

    def write(self, report: MunicipalNetworkPriorityReport) -> None: ...

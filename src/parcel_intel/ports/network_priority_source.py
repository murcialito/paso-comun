from typing import Protocol

from parcel_intel.domain.network_priority import MunicipalNetworkPriorityReport


class NetworkPrioritySource(Protocol):
    """Capacidad: leer el informe de prioridad de red de un municipio (historia #212;
    lo usará #215 para ordenar la cola de revisión).

    `None` es «sin fichero»; un fichero ilegible o con otro formato lanza
    `NetworkPriorityFileError`: un fichero roto no es «sin fichero»."""

    def get_report(self, municipality_code: str) -> MunicipalNetworkPriorityReport | None: ...

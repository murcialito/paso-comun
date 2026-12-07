from typing import Protocol

from parcel_intel.domain.barrier_signal import MunicipalBarrierReport


class BarrierSignalSource(Protocol):
    """Capacidad: leer el informe INTERNO de la señal `barrera_osm` de un municipio
    (historia #644, ADR 0121; lo usará la medición de #645). `None` es «sin fichero»; uno
    ilegible lanza `BarrierSignalFileError`."""

    def get_report(self, municipality_code: str) -> MunicipalBarrierReport | None: ...

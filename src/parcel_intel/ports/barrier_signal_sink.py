from typing import Protocol

from parcel_intel.domain.barrier_signal import MunicipalBarrierReport


class BarrierSignalSink(Protocol):
    """Capacidad: guardar el informe INTERNO de la señal `barrera_osm` de un municipio
    (historia #644, ADR 0121). Deriva de OpenStreetMap (ODbL): nunca se publica."""

    def write(self, report: MunicipalBarrierReport) -> None: ...

from typing import Protocol

from parcel_intel.domain.barrier_measurement import BarrierMeasurementReport


class BarrierMeasurementSink(Protocol):
    """Capacidad: guardar el informe AGREGADO de la medición de la señal de barreras de OSM
    (historia #645, ADR 0121 §11). Solo agregados; interno, no se publica."""

    def write(self, report: BarrierMeasurementReport) -> None: ...

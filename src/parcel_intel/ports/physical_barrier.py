from typing import Protocol

from parcel_intel.domain.geometry import BBox
from parcel_intel.domain.physical_barrier import BarrierDownload, BarrierKind


class BarrierDataUnavailableError(Exception):
    """No hay datos de barreras para ese tipo: caché ausente con `--sin-red`, canal caído o
    respuesta no válida. Nunca se traduce en «cero barreras»."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class PhysicalBarrierPort(Protocol):
    """Capacidad: barreras y accesos cerrados de OSM dentro de una caja (historia #643)."""

    def get_barriers_in_bbox(self, bbox: BBox, kind: BarrierKind) -> BarrierDownload:
        """`bbox` es la caja del término en EPSG:25830; el adapter la amplía. Lanza
        `BarrierDataUnavailableError` si no puede dar una descarga válida."""
        ...

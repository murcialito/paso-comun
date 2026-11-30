"""Trozos de un indicio de discrepancia (historia #414, ADR 0083).

Definición única de «trozo» para las señales por trozo (#414 zona edificada, #415
planeamiento, #416 retirada de trozos): la reutilizan todas en vez de recalcularla
(lección de #160). Solo stdlib.
"""

from parcel_intel.domain.convergence import image_axis
from parcel_intel.domain.geometry import Line, TrailShape


def indicio_pieces(zone: TrailShape) -> tuple[Line, ...]:
    """Trozos de un indicio: las líneas de `image_axis(zone)` (ADR 0054 §5), en su orden y sin
    filtrar. El trozo k de un indicio se identifica por (record_id, k). `record_id` incluye la
    zona redondeada (domain/discrepancy_detection.record_id), así que la pareja es estable
    mientras la zona no cambie."""
    return tuple(image_axis(zone).lines)

"""Eje de una vía desde su elemento completo de la IDEM (historia #1148, ADR 0184).

Una sola función para `tramos-indicio` y `publicar-vias`: el mismo cálculo y los mismos
umbrales, para que el km publicado sea el de los tramos.
"""

from parcel_intel.domain.geometry import Ring
from parcel_intel.domain.livestock_trail import LivestockTrail
from parcel_intel.domain.livestock_trail_route import route_id
from parcel_intel.domain.strip_axis import (
    AXIS_DENSIFY_STEP_M,
    AxisFailure,
    Segment,
    StripAxis,
    strip_axis,
)
from parcel_intel.ports.errors import StripSkeletonUnavailableError
from parcel_intel.ports.strip_skeleton import StripSkeletonPort


def element_axis(source: LivestockTrail, skeleton: StripSkeletonPort) -> StripAxis | AxisFailure:
    """Esqueleto de cada anillo densificado a `AXIS_DENSIFY_STEP_M` (`None` si no está
    disponible) y `strip_axis` del elemento."""
    parts: list[tuple[Ring, tuple[Segment, ...] | None]] = []
    for ring in source.geometry.rings:
        try:
            parts.append((ring, skeleton.skeleton(ring, AXIS_DENSIFY_STEP_M)))
        except StripSkeletonUnavailableError:
            parts.append((ring, None))
    return strip_axis(route_id(source.trail_code), source.length_m, parts)

from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.geometry import Line, PolygonPart


class EnclosedFacesPort(Protocol):
    """Capacidad: las caras cerradas de una red de líneas (historia #850, ADR 0150)."""

    def enclosed_faces(self, lines: Sequence[Line]) -> tuple[PolygonPart, ...]:
        """Caras de área > 0 que cierran las líneas (EPSG:25830), con sus huecos, ordenadas por
        (minx, miny) de su caja. Sin líneas, ninguna."""
        ...

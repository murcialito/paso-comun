from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.geometry import MultiLineGeometry, PolygonPart
from parcel_intel.domain.line_area_traversal import LineAreaTraversal


class LineAreaTraversalPort(Protocol):
    """Capacidad: cuánto de unas líneas cae en una banda alrededor de unas zonas y si cada
    línea cruza la unión de las zonas de lado a lado (historia #1021, ADR 0170)."""

    def traversals(
        self,
        lines: Sequence[MultiLineGeometry],
        zones: Sequence[tuple[PolygonPart, ...]],
        band_m: float,
        srid: int,
    ) -> tuple[LineAreaTraversal, ...]:
        """Uno por línea, en su orden. `srid` y las líneas en 25830, si no `ValueError`;
        `band_m < 0` también. Sin zonas: `band_m=0, crosses=False` para todas."""
        ...

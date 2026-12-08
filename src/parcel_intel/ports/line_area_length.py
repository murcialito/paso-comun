from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.geometry import MultiLineGeometry, PolygonPart
from parcel_intel.domain.indicio_planning_context import LineAreaLengths


class LineAreaLengthPort(Protocol):
    """Capacidad: metros de unas líneas dentro de unas zonas con huecos (historia #403, ADR
    0124). Es un port propio porque `LineZoneCoverPort` pasa por `Geometry`, que no modela
    huecos."""

    def lengths_inside(
        self,
        lines: Sequence[MultiLineGeometry],
        zones: Sequence[tuple[PolygonPart, ...]],
        srid: int,
    ) -> tuple[LineAreaLengths, ...]:
        """Uno por línea, en su orden. Las líneas deben ir en `srid`, y `srid` debe ser 25830:
        si no, `ValueError`. Sin zonas: `per_zone=()` y `union=0`. Solo cuentan las partes de
        dimensión 1 de la intersección; la unión de las zonas cuenta una vez lo solapado."""
        ...

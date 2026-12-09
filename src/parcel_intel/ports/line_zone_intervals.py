from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.geometry import Line, PolygonPart


class LineZoneIntervalsPort(Protocol):
    """Capacidad: dónde cae cada línea, a lo largo de ella, dentro de unas zonas elegidas, con
    el mismo reparto que `LineZoneCoverPort` (historia #706, ADR 0130). `LineZoneCoverPort`
    solo da metros y no se toca."""

    def intervals_inside(
        self,
        lines: Sequence[Line],
        zones: Sequence[tuple[PolygonPart, ...]],
        selected: frozenset[int],
    ) -> tuple[tuple[tuple[float, float], ...], ...]:
        """Por cada línea (EPSG:25830), los intervalos (desde, hasta) en metros a lo largo de
        la línea desde su primer punto de la parte que el reparto de `LineZoneCoverPort` (lo
        solapado cuenta para la primera zona en el orden de `zones`; el hueco no es zona)
        asigna a alguna zona cuyo índice está en `selected`. Ordenados, disjuntos (fundidos si
        se tocan), sin redondear. `selected` vacío → () por línea. Línea de < 2 puntos → ()."""
        ...

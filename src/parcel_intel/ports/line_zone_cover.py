from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.geometry import Geometry, Line


class LineZoneCoverPort(Protocol):
    """Capacidad: metros de cada línea dentro de cada zona, con lo solapado asignado a la
    primera zona (historia #415). Es un port porque el dominio no usa librerías de geometría
    (ADR 0032); `LineClippingPort` no basta (no resta lo ya asignado)."""

    def lengths_inside(
        self, lines: Sequence[Line], zones: Sequence[Geometry]
    ) -> tuple[tuple[float, ...], ...]:
        """Por cada línea (EPSG:25830), metros dentro de cada zona, en el orden de `zones`:
        lo que cae en varias cuenta solo para la primera. Resultado len(lines) x len(zones).
        Una zona con srid distinto de 25830 -> `ValueError`. Una línea de menos de 2 puntos
        -> todo 0. Solo partes de dimensión 1."""
        ...

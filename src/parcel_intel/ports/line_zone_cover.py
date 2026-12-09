from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.geometry import Line, PolygonPart


class LineZoneCoverPort(Protocol):
    """Capacidad: metros de cada línea dentro de cada zona, con lo solapado asignado a la
    primera zona (historia #415). Desde #697 las zonas llevan huecos (`PolygonPart`). Es un
    port porque el dominio no usa librerías de geometría (ADR 0032); `LineClippingPort` no
    basta (no resta lo ya asignado) y `LineAreaLengthPort` reparte lo solapado de otro modo."""

    def lengths_inside(
        self, lines: Sequence[Line], zones: Sequence[tuple[PolygonPart, ...]]
    ) -> tuple[tuple[float, ...], ...]:
        """Por cada línea (EPSG:25830), metros dentro de cada zona (una zona = sus partes,
        con huecos; el hueco no es zona), en el orden de `zones`: lo que cae en varias cuenta
        solo para la primera. Resultado len(lines) x len(zones). Una línea de menos de 2
        puntos -> todo 0. Solo partes de dimensión 1."""
        ...

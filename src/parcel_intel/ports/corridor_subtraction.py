from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.geometry import Geometry, Line, PolygonPart


class CorridorSubtractionPort(Protocol):
    """Capacidad: restar a una superficie los pasillos alrededor de unas líneas (historia #772,
    ADR 0136)."""

    def subtract_corridors(
        self, surface: Geometry, lines: Sequence[Line], half_width_m: float
    ) -> tuple[PolygonPart, ...]:
        """`surface − ⋃ buffer(línea, half_width_m, extremos planos)`; las líneas van en el CRS
        de `surface`. Solo partes de área > 0, con sus huecos, exterior antihorario y huecos
        horarios, y orden determinista como `PolygonPartClippingPort`. Vacío → `()`. Si ningún
        pasillo toca la superficie, devuelve sus anillos tal cual (mismo orden y vértices)."""
        ...

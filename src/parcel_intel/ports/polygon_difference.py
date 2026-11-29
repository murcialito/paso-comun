from typing import Protocol

from parcel_intel.domain.geometry import Geometry


class PolygonDifferencePort(Protocol):
    """Capacidad: área de la diferencia simétrica de dos superficies (historia #299).

    Es un port por la misma razón que `PolygonClippingPort`: el dominio no puede usar una
    librería de geometría y no se reimplementa a mano una operación booleana de polígonos.
    """

    def symmetric_difference_area(self, a: Geometry, b: Geometry) -> float:
        """Área de `a` Δ `b`, en unidades del CRS al cuadrado. Mismo srid (si difieren:
        `ValueError`). Una geometría vacía cuenta como superficie nula."""
        ...

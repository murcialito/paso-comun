from typing import Protocol

from parcel_intel.domain.geometry import Geometry, PolygonPart


class PolygonPartClippingPort(Protocol):
    """Capacidad: intersección exacta de un polígono con huecos con una superficie."""

    def clip_parts(
        self, subject: tuple[PolygonPart, ...], boundary: Geometry, srid: int
    ) -> tuple[PolygonPart, ...]:
        """Partes de `subject` dentro de `boundary` (mismo srid; si difieren, `ValueError`).

        Vacío → `()`. Solo partes de área > 0; exterior en sentido antihorario y huecos en
        sentido horario; orden determinista (partes por el primer vértice del exterior
        normalizado y huecos igual)."""
        ...

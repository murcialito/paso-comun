from typing import Protocol

from parcel_intel.domain.geometry import Ring
from parcel_intel.domain.strip_axis import Segment


class StripSkeletonPort(Protocol):
    """Capacidad: esqueleto (eje medio aproximado) de una parte de una franja (#458)."""

    def skeleton(self, part: Ring, step_m: float) -> tuple[Segment, ...]:
        """Aristas del diagrama de Voronoi de los puntos del contorno densificado cada
        `step_m` que quedan dentro de la parte (`covers`), EPSG:25830, extremos redondeados a
        0,01 m, cada arista con su extremo menor primero y la tupla ordenada. Una parte no
        válida se repara con `make_valid`; si no queda exactamente un polígono,
        `StripSkeletonUnavailableError`."""
        ...

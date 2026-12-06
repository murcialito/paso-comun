from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.geometry import Line, MultiLineGeometry
from parcel_intel.domain.street_directory_citation import LineProximity


class LineProximityCoverPort(Protocol):
    """Capacidad: metros de unas líneas a <= d de cada línea objetivo y de su unión (historia
    #625, ADR 0117). Es un port propio porque `LineBufferingPort` y `LineZoneCoverPort` pasan
    por `Geometry`, que no modela huecos: la zona de un vial en anillo se rellenaría entera."""

    def lengths_near(
        self, lines: Sequence[Line], targets: Sequence[MultiLineGeometry], distance_m: float
    ) -> LineProximity:
        """EPSG:25830. Un objetivo con srid distinto -> `ValueError`; `distance_m <= 0` ->
        `ValueError`. Sin objetivos -> `per_target=()`, `any_target=0`. Solo cuentan las partes
        de dimensión 1; las líneas de menos de 2 puntos o de longitud 0 no suman."""
        ...

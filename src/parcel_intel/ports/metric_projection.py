"""Port de proyección a coordenadas métricas — historia #547, ADR 0125.

La aplicación no puede importar `pyproj`: proyecta las líneas publicadas (EPSG:4326) a
EPSG:25830 a través de este port."""

from collections.abc import Sequence
from typing import Protocol


class MetricProjection(Protocol):
    def to_metric(self, points: Sequence[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
        """Puntos EPSG:4326 `(lon, lat)` → EPSG:25830 `(x, y)`, sin redondeo."""
        ...

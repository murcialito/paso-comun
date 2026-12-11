"""Port del plan de imágenes de revisión de un indicio (historia #760, ADR 0134 §4)."""

from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.review_imagery import ReviewImagery


class ReviewImageryPlanner(Protocol):
    def plan(
        self,
        lines: Sequence[Sequence[tuple[float, float]]],
        polygons: Sequence[Sequence[Sequence[tuple[float, float]]]],
    ) -> ReviewImagery | None:
        """Ventanas e imágenes WMS para el cuadro del tramo, desde su geometría en WGS84.
        None si no hay ningún segmento medible. Sin red: solo construye URL."""
        ...

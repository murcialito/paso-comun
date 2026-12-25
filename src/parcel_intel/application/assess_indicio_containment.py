"""Caso de uso de la regla `tramo_contenido@1` (historia #1024, ADR 0170): proyecta a EPSG:25830
los tramos de la colección revisable de un municipio y busca los pares contenidos. Sin red, sin
LLM y sin escribir nada; lo reutilizan el empaquetado y el despliegue del backoffice."""

from collections.abc import Sequence
from typing import Final

from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.indicio_containment import ContainmentAssessment, contained_pairs
from parcel_intel.domain.indicio_package import (
    PublishedIndicioFile,
    ReviewableIndicio,
    indicio_lines,
)
from parcel_intel.ports.metric_projection import MetricProjection

_METRIC_SRID: Final = 25830


class AssessIndicioContainmentUseCase:
    def __init__(self, projection: MetricProjection) -> None:
        self._projection = projection

    def assess(
        self, file: PublishedIndicioFile, items: Sequence[ReviewableIndicio]
    ) -> ContainmentAssessment:
        """`items` es la colección revisable de `file` (lo publicado más lo retirado por
        revisión, ADR 0153), la misma que está en el índice."""
        geometries: list[MultiLineGeometry | None] = []
        for item in items:
            lines = indicio_lines(item)
            if item.polygons or not lines:
                geometries.append(None)
                continue
            geometries.append(
                MultiLineGeometry(
                    lines=tuple(tuple(self._projection.to_metric(line)) for line in lines),
                    srid=_METRIC_SRID,
                )
            )
        return contained_pairs(file.municipality_code, items, geometries)

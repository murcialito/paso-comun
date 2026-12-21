from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.indicio_package import PublishedIndicioFile
from parcel_intel.domain.published_discrepancy import DiscrepancyLayerPublication
from parcel_intel.domain.published_layers import PublishedFile


class PublishedDiscrepancySink(Protocol):
    """Capacidad: publicar los indicios de discrepancia como ficheros estáticos (#94)."""

    def render(self, publication: DiscrepancyLayerPublication) -> PublishedIndicioFile:
        """La colección que `publish` escribiría para ese municipio, leída como la lee
        `PublishedIndicioSource` (mismas validaciones, 6 decimales, mismo orden). No escribe
        nada. Lanza `PublishedLayerError` como `publish` (#735, ADR 0129)."""
        ...

    def layer_text(self, publication: DiscrepancyLayerPublication) -> str:
        """El texto exacto que `publish` escribiría para `discrepancias/<ine>.geojson`, con las
        mismas barreras (#870, ADR 0153). No escribe nada."""
        ...

    def publish(
        self, publications: Sequence[DiscrepancyLayerPublication]
    ) -> tuple[PublishedFile, ...]:
        """Todo o nada: serializa y valida todos los ficheros y el índice en memoria
        antes de escribir el primero. Nunca borra ficheros publicados."""
        ...

from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.published_layers import PublishedFile
from parcel_intel.domain.published_strip import StripLayerPublication


class PublishedStripSink(Protocol):
    """Capacidad: publicar la capa `franjas` de varios municipios a la vez y retirar la de
    los que se quedan sin indicios aprobados (historia #538, ADR 0104)."""

    def publish(
        self, publications: Sequence[StripLayerPublication], retire: Sequence[str]
    ) -> tuple[tuple[PublishedFile, ...], tuple[str, ...]]:
        """Todo o nada: valida todo en memoria antes de escribir. Devuelve los ficheros
        publicados y los municipios de `retire` cuyo fichero existía y se ha retirado.
        Lanza `PublishedLayerError` (mensaje sin valores) y no escribe nada si algo falla."""
        ...

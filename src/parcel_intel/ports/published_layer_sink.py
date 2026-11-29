from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.published_layers import LayerPublication, PublishedFile


class PublishedLayerSink(Protocol):
    """Capacidad: publicar capas de trazados y de superficies como ficheros estáticos
    (historias #84 y #224)."""

    def publish(self, publications: Sequence[LayerPublication]) -> tuple[PublishedFile, ...]:
        """Todo o nada: serializa y valida todas las capas y el índice en memoria
        antes de escribir el primer fichero. Nunca borra ficheros publicados."""
        ...

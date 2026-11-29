"""Lectura de la geometría métrica de las capas de trazados ya publicadas (historia #292)."""

from typing import Protocol

from parcel_intel.domain.inventory_connections import ConnectionLayerElement, ConnectionLayerId
from parcel_intel.ports.kit_campo import PublishedLayerFileError  # se reutiliza, no se duplica

__all__ = ["PublishedLayerFileError", "PublishedTrailLayerSource"]


class PublishedTrailLayerSource(Protocol):
    """Capacidad: leer la geometría métrica de una capa de trazados ya publicada (#292)."""

    def read(
        self, layer: ConnectionLayerId, municipality_code: str
    ) -> tuple[ConnectionLayerElement, ...] | None:
        """`None` si la capa no está publicada para el municipio; `PublishedLayerFileError`
        si está y no es válida. Geometrías en EPSG:25830; solo `nombre` y `tipo`."""
        ...

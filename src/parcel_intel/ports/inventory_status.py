"""Puertos del estado del inventario de caminos por municipio — historia #238, ADR 0144."""

from typing import Protocol

from parcel_intel.domain.inventory_status import (
    InventoryStatusCatalog,
    PublishedInventory,
    PublishedInventoryFile,
)


class InventoryStatusFileError(Exception):
    """El fichero curado del estado del inventario falta o no cumple el formato. Se rechaza
    entero; el detalle nombra campo y posición («municipio 3: estado») y nunca un valor."""

    def __init__(self, location: str, detail: str) -> None:
        self.location = location
        self.detail = detail
        super().__init__(f"{location}: {detail}")


class InventoryStatusSource(Protocol):
    """Capacidad: leer el estado curado del inventario de caminos de los municipios."""

    def load(self) -> InventoryStatusCatalog:
        """`InventoryStatusFileError` si el fichero falta o no vale."""
        ...

    def location(self) -> str: ...


class InventoryStatusSink(Protocol):
    """Capacidad: publicar el estado del inventario como fichero estático, todo o nada."""

    def publish(self, inventory: PublishedInventory) -> PublishedInventoryFile: ...

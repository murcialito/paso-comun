"""Caso de uso: publicar el estado del inventario de caminos por municipio (historia #238,
ADR 0144).

Carga el dato curado, lo valida contra el ámbito con la marca vigente de los textos y lo pasa
al sink. Todo o nada: cualquier error se propaga sin llamar al sink. La marca entra como
función para leerla del módulo en cada llamada (un test puede retirarla).
"""

from collections.abc import Callable, Sequence

from parcel_intel.domain.inventory_status import (
    PublishedInventoryFile,
    build_published_inventory,
)
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.ports.inventory_status import InventoryStatusSink, InventoryStatusSource


class PublishInventoryStatusUseCase:
    def __init__(
        self,
        source: InventoryStatusSource,
        sink: InventoryStatusSink,
        validation: Callable[[], TextValidation | None],
    ) -> None:
        self._source = source
        self._sink = sink
        self._validation = validation

    def execute(self, scope: Sequence[str]) -> PublishedInventoryFile:
        codes = list(dict.fromkeys(scope))
        if not codes:
            raise ValueError("sin municipios que publicar")
        catalog = self._source.load()
        inventory = build_published_inventory(catalog, codes, self._validation())
        return self._sink.publish(inventory)

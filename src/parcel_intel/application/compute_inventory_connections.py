"""Caso de uso: conexiones y coincidencias de un tramo con las capas publicadas (#292, ADR 0073).

Lee por el port solo lo ya publicado (`vias_pecuarias` y `camino_actual` del municipio) y
delega el cálculo en el dominio. Sin reloj, sin red, sin LLM. No tiene comando propio: lo
consume el comando `dossier` (#192) para rellenar `InventorySheet.connections`.
"""

from parcel_intel.domain.dossier_inventory import Stretch
from parcel_intel.domain.inventory_connections import (
    ConnectionsError,
    ConnectionsResult,
    check_connection_inputs,
    compute_connections,
)
from parcel_intel.ports.published_trail_layers import PublishedTrailLayerSource


class ComputeInventoryConnectionsUseCase:
    def __init__(self, source: PublishedTrailLayerSource) -> None:
        self._source = source

    def execute(self, municipality_code: str, stretch_m: Stretch) -> ConnectionsResult:
        """`ConnectionsError` si la entrada no vale (antes de leer ninguna capa) o si no hay
        ninguna capa publicada. `PublishedLayerFileError` se propaga tal cual: un fichero
        roto no es una capa ausente."""
        check_connection_inputs(municipality_code, stretch_m)
        livestock = self._source.read("vias_pecuarias", municipality_code)
        network = self._source.read("camino_actual", municipality_code)
        if livestock is None and network is None:
            raise ConnectionsError(
                f"municipio {municipality_code}",
                "ninguna capa publicada (vias_pecuarias, camino_actual)",
            )
        return compute_connections(stretch_m, livestock, network)

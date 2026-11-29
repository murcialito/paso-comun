"""Tests del caso de uso de conexiones de la ficha de inventario (historia #292)."""

import pytest

from parcel_intel.application.compute_inventory_connections import (
    ComputeInventoryConnectionsUseCase,
)
from parcel_intel.domain.dossier_inventory import Stretch
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.inventory_connections import (
    CONNECTION_IGN_MATCH,
    ConnectionLayerElement,
    ConnectionLayerId,
    ConnectionsError,
)
from parcel_intel.ports.published_trail_layers import PublishedLayerFileError

X0, Y0 = 460_000.0, 4_435_000.0
STRETCH: Stretch = (((X0, Y0), (X0 + 100, Y0)),)
ROAD = ConnectionLayerElement(
    "camino_actual",
    "1",
    None,
    None,
    MultiLineGeometry(lines=(((X0 - 50, Y0), (X0 + 150, Y0)),), srid=25830),
)


class Source:
    def __init__(self, broken: ConnectionLayerId | None = None) -> None:
        self.broken = broken
        self.calls: list[tuple[str, str]] = []

    def read(
        self, layer: ConnectionLayerId, municipality_code: str
    ) -> tuple[ConnectionLayerElement, ...] | None:
        self.calls.append((layer, municipality_code))
        if layer == self.broken:
            raise PublishedLayerFileError("site/datos/x.geojson: no se puede leer")
        return (ROAD,) if layer == "camino_actual" else None


def test_lee_las_dos_capas_del_municipio_y_calcula() -> None:
    source = Source()
    result = ComputeInventoryConnectionsUseCase(source).execute("28043", STRETCH)
    assert source.calls == [("vias_pecuarias", "28043"), ("camino_actual", "28043")]
    assert [c.description for c in result.connections] == [
        CONNECTION_IGN_MATCH.format(metros="100")
    ]
    assert result.missing_layers == ("vias_pecuarias",)


@pytest.mark.parametrize("broken", ["vias_pecuarias", "camino_actual"])
def test_un_fichero_roto_no_es_una_capa_ausente(broken: ConnectionLayerId) -> None:
    with pytest.raises(PublishedLayerFileError):
        ComputeInventoryConnectionsUseCase(Source(broken)).execute("28043", STRETCH)


def test_municipio_no_valido_no_lee_nada() -> None:
    source = Source()
    with pytest.raises(ConnectionsError) as caught:
        ComputeInventoryConnectionsUseCase(source).execute("x", STRETCH)
    assert caught.value.field == "municipio"
    assert source.calls == []

"""Ports de la descarga Shapefile de Catastro (historia #299, ADR 0072). Dos ports de un método
(criterio del ADR 0002): el inventario no lee registros; los registros solo se piden por
municipio y con lista blanca de campos."""

from typing import Protocol

from parcel_intel.domain.cadastral_shapefile import (
    MunicipalityShapefileRecords,
    ShapefileInventory,
)


class CadastralShapefileInventoryPort(Protocol):
    def inventory(self) -> ShapefileInventory:
        """Unidades, capas y cabeceras de la descarga; no lee registros (salvo el primero de
        las capas que dan el código de municipio). Lanza `ShapefileInputError` si la entrada no
        existe o no tiene ningún `.shp`."""
        ...


class CadastralShapefileRecordsPort(Protocol):
    def read_municipality(self, municipality_code: str) -> MunicipalityShapefileRecords:
        """Registros de lista blanca de `PARCELA`, `ELEMLIN` y `ELEMTEX` del municipio.
        Lanza `ShapefileMunicipalityNotFoundError` si ninguna unidad tiene ese código,
        `ShapefileAmbiguousMunicipalityError` si hay dos unidades del mismo código y tipo, y
        `ShapefileFormatError` si una capa no se puede leer."""
        ...

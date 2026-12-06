from typing import Protocol

from parcel_intel.domain.archive_citation import ArchiveCatalog


class ArchiveCatalogSource(Protocol):
    """Capacidad: leer el catálogo curado de citas de archivo de un municipio (#623, ADR 0112).

    Sin fichero → None («sin catálogo», no es fallo). Un fichero que no cumple el formato
    lanza `ArchiveCatalogFileError`; el mensaje no repite valores."""

    def catalog(self, municipality_code: str) -> ArchiveCatalog | None: ...

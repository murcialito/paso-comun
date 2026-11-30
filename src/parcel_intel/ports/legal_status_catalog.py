from typing import Protocol

from parcel_intel.domain.legal_status import LegalStatusCatalog


class LegalStatusCatalogPort(Protocol):
    """Capacidad: leer el estado jurídico curado de las vías pecuarias de un municipio
    (historia #390, ADR 0082)."""

    def get_catalog(self, municipality_code: str) -> LegalStatusCatalog | None:
        """None si no hay fichero (sin datos). Lanza `LegalStatusCatalogFileError` si el
        fichero existe y no vale; nunca `None` en ese caso."""
        ...

    def location(self, municipality_code: str) -> str:
        """Dónde está el fichero del municipio, para prefijar los mensajes de error."""
        ...

from typing import Protocol

from parcel_intel.domain.legal_width import LegalWidthCatalog


class LegalWidthCatalogPort(Protocol):
    """Capacidad: leer la anchura legal curada de las vías pecuarias de un municipio
    (historia #283, ADR 0072)."""

    def get_catalog(self, municipality_code: str) -> LegalWidthCatalog | None:
        """None si no hay fichero (sin orden localizada). Lanza `LegalWidthCatalogFileError`
        si el fichero existe y no vale (ilegible, clave desconocida, campo que falta,
        estado fuera de la lista...); nunca `None` en ese caso."""
        ...

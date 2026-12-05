from typing import Protocol

from parcel_intel.domain.report_recipient import RecipientCatalog


class RecipientCatalogSource(Protocol):
    """Capacidad: leer el catálogo curado de destinatarios de los informes (#568, ADR 0105).

    Un fichero ausente o que no cumple el formato lanza `RecipientCatalogFileError`
    (nunca un catálogo vacío por defecto: el vacío es un fichero válido con la lista
    vacía); el mensaje no repite el valor rechazado."""

    def catalog(self) -> RecipientCatalog: ...

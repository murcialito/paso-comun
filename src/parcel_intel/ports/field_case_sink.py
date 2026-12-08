"""Port de escritura de los casos de campo — historia #547, ADR 0125."""

from typing import Protocol

from parcel_intel.domain.field_case import FieldCaseFile


class FieldCaseSink(Protocol):
    """Capacidad: escribir, retirar y comparar `curated/validacion/campo/<ine>.json`."""

    def write(self, file: FieldCaseFile) -> None:
        """Valida el documento entero con su esquema y lo escribe de forma atómica. Lanza
        `FieldCaseSinkError` (motivo sin valores) si no puede; el fichero anterior queda."""
        ...

    def remove(self, municipality_code: str) -> None:
        """Borra el fichero del municipio si existe."""
        ...

    def matches(self, municipality_code: str, file: FieldCaseFile | None) -> bool:
        """¿Los bytes en disco son los que se escribirían? `None` = el fichero no debe
        existir."""
        ...

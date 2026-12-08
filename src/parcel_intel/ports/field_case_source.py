"""Port de lectura de los casos de campo — historia #547, ADR 0125."""

from typing import Protocol

from parcel_intel.domain.field_case import FieldCaseFile


class FieldCaseSource(Protocol):
    """Capacidad: leer `curated/validacion/campo/<ine>.json` (formato `casos_campo@1`). Lo
    consume #548 para medir la precisión."""

    def read(self, municipality_code: str) -> FieldCaseFile | None:
        """`None` si el municipio no tiene fichero. Lanza `FieldCaseFileError` (detalle sin
        valores) si existe y no es válido."""
        ...

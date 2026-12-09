"""Puertos del resumen de importación de decisiones — historia #709 (hija A2 de #707)."""

from pathlib import Path
from typing import Protocol

from parcel_intel.domain.import_summary import ImportSummary


class ImportSummarySink(Protocol):
    """Capacidad: escribir un `resumen_importacion@1` en `path`, determinista. Un fallo lanza
    `ImportSummaryFileError`."""

    def write(self, summary: ImportSummary, path: Path) -> None: ...


class ImportSummarySource(Protocol):
    """Capacidad: leer un `resumen_importacion@1`. Un fichero ilegible o que no cumple el
    esquema lanza `ImportSummaryFileError` (sin valores)."""

    def read(self, path: Path) -> ImportSummary: ...

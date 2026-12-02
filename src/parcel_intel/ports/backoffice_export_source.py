from typing import Protocol

from parcel_intel.domain.backoffice_export import BackofficeExport


class BackofficeExportSource(Protocol):
    """Capacidad: leer una exportación `exportacion@1` del backoffice (historia #418,
    ADR 0089 §5). `entry` es la etiqueta opaca que da la composition root (la ruta, en el
    adapter de ficheros). Un fichero ausente, ilegible o que no cumple el formato lanza
    `BackofficeExportFileError`; el detalle nunca repite un valor del fichero."""

    def read(self, entry: str) -> BackofficeExport: ...

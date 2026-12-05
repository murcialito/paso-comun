from typing import Protocol

from parcel_intel.domain.indicio_backoffice_export import IndicioBackofficeExport


class IndicioExportSource(Protocol):
    """Capacidad: leer una exportación `exportacion_indicios@1` del backoffice (historia #566,
    ADR de #513 §9). `entry` es la etiqueta opaca que da la composition root (la ruta, en el
    adapter de ficheros). Un fichero ausente, ilegible o que no cumple el formato lanza
    `IndicioExportFileError`; el detalle nunca repite un valor del fichero."""

    def read(self, entry: str) -> IndicioBackofficeExport: ...

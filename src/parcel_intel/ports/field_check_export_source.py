from typing import Protocol

from parcel_intel.domain.field_check_import import FieldCheckExport


class FieldCheckExportSource(Protocol):
    """Capacidad: leer una exportación `exportacion_campo@1` del backoffice (historia #658,
    ADR 0123 §6). `entry` es la etiqueta opaca que da la composition root (la ruta, en el
    adapter de ficheros). Un fichero ausente, ilegible o que no cumple el formato lanza
    `FieldCheckExportFileError`; el detalle nunca repite un valor del fichero."""

    def read(self, entry: str) -> FieldCheckExport: ...

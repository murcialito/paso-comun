from typing import Protocol

from parcel_intel.domain.strip_review_import import StripBackofficeExport


class StripExportSource(Protocol):
    """Capacidad: leer una exportación `exportacion_franjas@1` del backoffice (historia #775).
    `entry` es la etiqueta opaca que da la composition root (la ruta, en el adapter de ficheros).
    Un fichero ausente, ilegible o que no cumple el formato lanza `StripExportFileError`; el
    detalle nunca repite un valor del fichero."""

    def read(self, entry: str) -> StripBackofficeExport: ...

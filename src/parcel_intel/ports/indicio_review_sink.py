from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.indicio_backoffice_export import IndicioReviewerFile


class IndicioReviewSink(Protocol):
    """Capacidad: escribir, todo o nada, ficheros `revisiones/<revisora>.json` de indicios de un
    municipio (formato de #565; historia #566). Los ficheros de `revisiones/` que no están en
    `files` quedan con los mismos bytes. Un fallo lanza `IndicioReviewSinkError` y deja
    `revisiones/` como estaba."""

    def write_reviewer_files(
        self, municipality_code: str, files: Sequence[IndicioReviewerFile]
    ) -> None: ...

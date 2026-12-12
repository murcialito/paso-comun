from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.strip_review_import import StripReviewerFile


class StripReviewSink(Protocol):
    """Capacidad: escribir, todo o nada, ficheros `revisiones/<revisora>.json` de franjas de un
    municipio (formato de #534; historia #775). Los ficheros de `revisiones/` que no están en
    `files` quedan con los mismos bytes. Un fallo lanza `StripReviewSinkError` y deja
    `revisiones/` como estaba."""

    def write_reviewer_files(
        self, municipality_code: str, files: Sequence[StripReviewerFile]
    ) -> None: ...

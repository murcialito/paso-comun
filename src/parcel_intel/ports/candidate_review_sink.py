from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.backoffice_export import ReviewerFile


class CandidateReviewSink(Protocol):
    """Capacidad: escribir, todo o nada, ficheros `revisiones/<revisora>.json` de un
    municipio (formato de #237; historia #418). Los ficheros de `revisiones/` que no están en
    `files` quedan con los mismos bytes. Un fallo lanza `CandidateReviewSinkError` y deja
    `revisiones/` como estaba."""

    def write_reviewer_files(
        self, municipality_code: str, files: Sequence[ReviewerFile]
    ) -> None: ...

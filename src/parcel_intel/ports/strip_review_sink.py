from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.strip_review_import import StripReviewerFile, WithdrawnStripReviewerFile


class StripReviewSink(Protocol):
    """Capacidad: escribir, todo o nada, ficheros `revisiones/<revisora>.json` de franjas y
    `retirados/<revisora>.json` de trozos retirados de un municipio (formato de #534; historias
    #775 y #785). Los ficheros de cada directorio que no están en `files` o `withdrawn_files`
    quedan con los mismos bytes, y un directorio sin ficheros que escribir no se toca. Un fallo
    lanza `StripReviewSinkError` y deja los dos directorios como estaban."""

    def write_reviewer_files(
        self,
        municipality_code: str,
        files: Sequence[StripReviewerFile],
        withdrawn_files: Sequence[WithdrawnStripReviewerFile] = (),
    ) -> None: ...

from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.field_check_import import FieldCheckReviewerFile


class FieldCheckSink(Protocol):
    """Capacidad: escribir, todo o nada, los ficheros `campo/<ine>/<revisora>.json` de un
    municipio (formato `campo@1` de #655; historia #658). Los ficheros del directorio que no
    están en `files` quedan con los mismos bytes. Un fallo lanza `FieldCheckSinkError` y deja el
    directorio del municipio como estaba."""

    def write_reviewer_files(
        self, municipality_code: str, files: Sequence[FieldCheckReviewerFile]
    ) -> None: ...

"""Escritura de los dossiers en `<salida>/<ine>/<candidate_id>.html` (historia #192).

Atómica (fichero temporal + renombrado) y solo bajo `<salida>`: el código de municipio y el
`candidate_id` se validan antes de formar la ruta, así que nada puede salir de ella.
"""

import os
import re
import tempfile
from pathlib import Path

from parcel_intel.ports.errors import DossierSinkError

_CODE_RE = re.compile(r"[0-9]{5}")
_ID_RE = re.compile(r"[0-9a-f]{16}")


class FileDossierSink:
    def __init__(self, output_dir: Path) -> None:
        self._output_dir = output_dir

    def write(self, municipality_code: str, candidate_id: str, html: str) -> str:
        if not _CODE_RE.fullmatch(municipality_code) or not _ID_RE.fullmatch(candidate_id):
            raise DossierSinkError("código de municipio o identificador no válidos")
        directory = self._output_dir / municipality_code
        target = directory / f"{candidate_id}.html"
        temporary: str | None = None
        try:
            directory.mkdir(parents=True, exist_ok=True)
            fd, temporary = tempfile.mkstemp(dir=directory, prefix=".dossier-", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(html)
            os.replace(temporary, target)
            temporary = None
        except OSError as error:
            raise DossierSinkError("error de escritura en el directorio de salida") from error
        finally:
            if temporary is not None:
                Path(temporary).unlink(missing_ok=True)
        return str(target)

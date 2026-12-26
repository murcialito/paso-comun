"""Escritor del informe interno de reglas candidatas — historia #1048, ADR de #1041 §6.

Un solo fichero (por defecto `data/derived/candidatas_reglas/informe.json`), UTF-8, escrito en un
temporal del mismo directorio y renombrado: nunca queda a medias. El texto ya viene validado por
el dominio; el motivo de un fallo es fijo, sin rutas.
"""

import os
import tempfile
from pathlib import Path

from parcel_intel.ports.errors import RuleCandidateReportWriteError

DEFAULT_REPORT_PATH = Path("data/derived/candidatas_reglas/informe.json")
DISK = "informe de reglas candidatas: no se ha podido escribir"


class RuleCandidateReportFile:
    def __init__(self, path: Path = DEFAULT_REPORT_PATH) -> None:
        self._path = path

    def write(self, text: str) -> None:
        temporary: str | None = None
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            handle, temporary = tempfile.mkstemp(dir=self._path.parent, suffix=".tmp")
            with os.fdopen(handle, "w", encoding="utf-8", newline="") as stream:
                stream.write(text)
            os.replace(temporary, self._path)
            temporary = None
        except OSError as error:
            raise RuleCandidateReportWriteError(DISK) from error
        finally:
            if temporary is not None:
                Path(temporary).unlink(missing_ok=True)

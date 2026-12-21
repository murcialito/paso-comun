"""Escritor de la colección revisable interna de los indicios (historia #870, ADR 0153).

`<directorio>/<ine>.geojson`, escritura atómica. Interno: el composition root rechaza un
directorio bajo `site/`. Sin red ni dependencias nuevas."""

import re
from pathlib import Path

from parcel_intel.adapters.road_layer_files.common import write_atomic
from parcel_intel.ports.errors import RevisableIndicioWriteError

_MUNICIPALITY_RE = re.compile(r"^[0-9]{5}$")
_NOT_WRITTEN = "no se ha podido escribir la colección revisable"


class GeoJsonRevisableIndicioWriter:
    """Implementa `RevisableIndicioSink`."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def _name(self, municipality_code: str) -> str:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise RevisableIndicioWriteError(_NOT_WRITTEN)
        return f"{municipality_code}.geojson"

    def write(self, municipality_code: str, text: str) -> None:
        name = self._name(municipality_code)
        try:
            write_atomic(self._directory, name, text)
        except OSError as error:
            raise RevisableIndicioWriteError(_NOT_WRITTEN) from error

    def remove(self, municipality_code: str) -> None:
        name = self._name(municipality_code)
        try:
            (self._directory / name).unlink(missing_ok=True)
        except OSError as error:
            raise RevisableIndicioWriteError(_NOT_WRITTEN) from error

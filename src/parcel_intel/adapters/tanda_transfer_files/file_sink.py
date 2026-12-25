"""Escritor del mapa de traslados de una tanda en revisión — historia #1043, ADR 0171.

Escribe `<raíz>/<ine>/traslados_tanda.json` con un temporal en el mismo directorio y
`os.replace`: el fichero o está entero o no está. Nunca crea el directorio del municipio (lo
crea `revision-tanda` con sus paquetes): sin él, falla con un mensaje fijo. Sin rutas ni valores
en los mensajes.
"""

import os
import re
from collections.abc import Mapping
from pathlib import Path

from parcel_intel.adapters.published_layers.geojson_sink import dump_compact
from parcel_intel.domain.tanda_transfer import TANDA_TRANSFER_FILE_NAME
from parcel_intel.ports.errors import TandaTransferFileError

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")


class FileTandaTransferSink:
    def __init__(self, root: Path) -> None:
        self._root = root

    def write(self, municipality_code: str, document: Mapping[str, object]) -> str:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise TandaTransferFileError("código de municipio no válido")
        directory = self._root / municipality_code
        if not directory.is_dir() or directory.is_symlink():
            raise TandaTransferFileError("el municipio no tiene directorio de paquetes")
        target = directory / TANDA_TRANSFER_FILE_NAME
        temporary = directory / f".{TANDA_TRANSFER_FILE_NAME}.tmp"
        try:
            temporary.write_text(dump_compact(dict(document)), encoding="utf-8")
            os.replace(temporary, target)
        except OSError as error:
            temporary.unlink(missing_ok=True)
            raise TandaTransferFileError("no se pudo escribir el fichero") from error
        return f"{municipality_code}/{TANDA_TRANSFER_FILE_NAME}"

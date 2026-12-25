from collections.abc import Mapping
from typing import Protocol


class TandaTransferSink(Protocol):
    """Capacidad: escribir el mapa de traslados de una tanda en revisión de un municipio
    (historia #1043, ADR 0171)."""

    def write(self, municipality_code: str, document: Mapping[str, object]) -> str:
        """Escribe `<raíz>/<ine>/traslados_tanda.json` (escritura atómica) y devuelve la ruta
        relativa a la raíz. Lanza `TandaTransferFileError` (mensaje fijo) si no puede."""
        ...

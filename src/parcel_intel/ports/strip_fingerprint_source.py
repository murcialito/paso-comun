from collections.abc import Mapping
from typing import Protocol


class StripFingerprintSource(Protocol):
    """Capacidad: las huellas vigentes de las franjas de un municipio, por `franja_id`
    (`<señal>/<pieza>`; historia #775). `None` es «sin índice o sin ficheros de origen». Un origen
    ilegible o que no cumple el formato lanza `StripFingerprintFileError`, o el error del caso
    de uso que lo envuelve; no equivale a «sin huellas»."""

    def fingerprints(self, municipality_code: str) -> Mapping[str, str] | None: ...

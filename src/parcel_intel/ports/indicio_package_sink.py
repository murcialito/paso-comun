"""Port de escritura de los paquetes de indicios de un municipio (historia #563)."""

from collections.abc import Mapping
from typing import Protocol

from parcel_intel.ports.evidence_package_sink import WrittenPackages


class IndicioPackageSink(Protocol):
    """Capacidad: escribir los paquetes de indicios de UN municipio, todo o nada.

    `documents` es `{nombre de fichero: documento}` e incluye `indice.json`. Serializa, pasa
    `indicio_package_problems` a cada documento y comprueba `INDICIO_PACKAGE_MAX_BYTES` ANTES
    de escribir nada; si algo falla, lanza `IndicioPackageRejectedError` y el directorio
    anterior queda intacto. Un `OSError` se convierte en `IndicioPackageWriteError`. Si todo
    vale, sustituye el directorio entero del municipio."""

    def write(
        self, municipality_code: str, documents: Mapping[str, Mapping[str, object]]
    ) -> WrittenPackages: ...

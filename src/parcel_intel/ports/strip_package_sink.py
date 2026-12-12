"""Port de escritura de los paquetes de franjas de un municipio (historia #771)."""

from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.strip_package import StripIndex, StripPackage, WithdrawnStripPackage
from parcel_intel.ports.evidence_package_sink import WrittenPackages


class StripPackageSink(Protocol):
    """Capacidad: escribir los paquetes de franjas de UN municipio, todo o nada.

    Reproyecta la geometría a EPSG:4326, añade el cuadro de imágenes de revisión y el centro,
    pasa `strip_package_problems` a cada documento serializado y comprueba el tope de bytes
    ANTES de escribir nada; si algo falla, lanza `StripPackageRejectedError` y el directorio
    anterior queda intacto. Los paquetes de trozo retirado (#783) van en
    `retirado/<pieza>/<k>.json`. Un `OSError` se convierte en `StripPackageWriteError`. Si todo
    vale, sustituye el directorio entero del municipio."""

    def write(
        self,
        municipality_code: str,
        packages: Sequence[StripPackage | WithdrawnStripPackage],
        index: StripIndex,
    ) -> WrittenPackages: ...

"""Port de escritura de los paquetes de evidencia de un municipio (historia #393, ADR 0080)."""

from dataclasses import dataclass
from typing import Protocol

from parcel_intel.domain.evidence_package import MunicipalEvidencePackages


@dataclass(frozen=True)
class WrittenPackages:
    directory: str  # relativo a la raíz de salida: "<ine>"
    files: int  # paquetes + índice
    size_bytes: int  # suma


class EvidencePackageSink(Protocol):
    """Capacidad: escribir los paquetes de evidencia de UN municipio, todo o nada.

    Serializa, pasa `package_document_problems` a cada documento y comprueba
    `PACKAGE_MAX_BYTES` ANTES de escribir nada; si algo falla, lanza
    `EvidencePackageRejectedError` y el directorio anterior del municipio queda intacto.
    Un `OSError` se convierte en `EvidencePackageWriteError`. Si todo vale, sustituye el
    directorio entero (los paquetes de candidatos que ya no existen desaparecen)."""

    def write(self, packages: MunicipalEvidencePackages) -> WrittenPackages: ...

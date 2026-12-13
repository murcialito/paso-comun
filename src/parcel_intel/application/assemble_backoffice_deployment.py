"""Armar el directorio de despliegue del backoffice (historia #436, ADR 0078 §6 y 0080).

Valida cada paquete y cada índice con `package_document_problems`, casa el índice con sus
paquetes y solo entonces pide al port armar el directorio. Sin red ni LLM."""

from dataclasses import dataclass

from parcel_intel.domain.evidence_package import (
    INDEX_FILE_NAME,
    PACKAGE_MAX_BYTES,
    index_package_problems,
    package_document_problems,
)
from parcel_intel.domain.indicio_crossings_document import (
    INDICIO_CROSSINGS_FILE_NAME,
    INDICIO_CROSSINGS_MAX_BYTES,
    crossings_index_problems,
    indicio_crossings_problems,
)
from parcel_intel.domain.indicio_package import (
    INDICIO_PACKAGE_MAX_BYTES,
    index_indicio_package_problems,
    indicio_package_problems,
)
from parcel_intel.domain.indicio_review_texts import (
    IndicioReviewTextsError,
    check_indicio_review_texts,
)
from parcel_intel.domain.strip_package import (
    STRIP_INDEX_FILE_NAME,
    STRIP_PACKAGE_MAX_BYTES,
    index_strip_package_problems,
    strip_package_problems,
)
from parcel_intel.domain.strip_review_texts import (
    StripReviewTextsError,
    check_strip_review_texts,
)
from parcel_intel.ports.backoffice_deployment import (
    BackofficeDeploymentDirectory,
    MunicipalDeployment,
    MunicipalPackageFiles,
)
from parcel_intel.ports.errors import (
    BackofficeDeploymentMissingIndicioPackagesError,
    BackofficeDeploymentMissingPackagesError,
    BackofficeDeploymentMissingStripPackagesError,
    BackofficeDeploymentRejectedError,
)


@dataclass(frozen=True)
class AssembleResult:
    municipalities: tuple[MunicipalDeployment, ...]
    total_files: int
    indicio_municipalities: tuple[MunicipalDeployment, ...] = ()
    strip_municipalities: tuple[MunicipalDeployment, ...] = ()


def candidate_package_problems(code: str, files: MunicipalPackageFiles) -> list[str]:
    """Problemas de los paquetes de candidatos de un municipio, cada uno con el prefijo
    `<code>/`. Es la barrera que comparten `armar-backoffice` y `datos-privados
    subir-paquetes` (historia #652): los mensajes no cambian al reutilizarla."""
    if files.index is None:
        return [f"{code}/{INDEX_FILE_NAME}: falta o no es un JSON legible"]
    found = [f"{INDEX_FILE_NAME}: {p}" for p in package_document_problems(files.index, "indice")]
    for name, document in sorted(files.documents.items()):
        if document is not None:
            found += [f"{name}: {p}" for p in package_document_problems(document, "paquete")]
    found += index_package_problems(files.index, files.documents)
    found += [
        f"{name}: pesa {size} bytes, por encima del tope de {PACKAGE_MAX_BYTES}"
        for name, size in sorted(files.sizes.items())
        if size > PACKAGE_MAX_BYTES
    ]
    return [f"{code}/{item}" for item in found]


def strip_package_set_problems(files: MunicipalPackageFiles) -> list[str]:
    """Barrera, tope y casación índice ↔ paquetes de franjas (#774, ADR 0135 §3 y §5)."""
    if files.index is None:
        return [f"{STRIP_INDEX_FILE_NAME}: falta o no es un JSON legible"]
    found = [f"{STRIP_INDEX_FILE_NAME}: {p}" for p in strip_package_problems(files.index, "indice")]
    for name, document in sorted(files.documents.items()):
        if document is not None:
            found += [f"{name}: {p}" for p in strip_package_problems(document, "paquete")]
    found += index_strip_package_problems(files.index, files.documents)
    found += [
        f"{name}: pesa {size} bytes, por encima del tope de {STRIP_PACKAGE_MAX_BYTES}"
        for name, size in sorted(files.sizes.items())
        if size > STRIP_PACKAGE_MAX_BYTES
    ]
    return found


class AssembleBackofficeDeploymentUseCase:
    def __init__(self, directory: BackofficeDeploymentDirectory) -> None:
        self._directory = directory

    def execute(
        self,
        municipality_codes: tuple[str, ...],
        indicio_codes: tuple[str, ...] = (),
        strip_codes: tuple[str, ...] = (),
    ) -> AssembleResult:
        problems = list(self._directory.source_problems())
        if problems:
            raise BackofficeDeploymentRejectedError(tuple(problems))
        if indicio_codes:
            # Historia #567 (ADR 0107 §8): sin la marca vigente de los textos nuevos no se
            # arma nada de indicios (ni nada más: todo o nada).
            try:
                check_indicio_review_texts()
            except IndicioReviewTextsError as error:
                raise BackofficeDeploymentRejectedError((error.reason,)) from error
        if strip_codes:
            # Historia #774 (ADR 0135 §7): sin la marca vigente de los textos de franjas no se
            # arma nada (ni nada más: todo o nada).
            try:
                check_strip_review_texts()
            except StripReviewTextsError as error:
                raise BackofficeDeploymentRejectedError((error.reason,)) from error
        for code in municipality_codes:
            files = self._directory.read_packages(code)
            if files is None:
                raise BackofficeDeploymentMissingPackagesError(code)
            problems += candidate_package_problems(code, files)
        for code in indicio_codes:
            indicio_files = self._directory.read_indicio_packages(code)
            if indicio_files is None:
                raise BackofficeDeploymentMissingIndicioPackagesError(code)
            problems += [
                f"indicios {code}/{item}" for item in self._indicio_problems(indicio_files)
            ]
        for code in strip_codes:
            strip_files = self._directory.read_strip_packages(code)
            if strip_files is None:
                raise BackofficeDeploymentMissingStripPackagesError(code)
            problems += [f"franjas {code}/{item}" for item in self._strip_problems(strip_files)]
        if problems:
            raise BackofficeDeploymentRejectedError(tuple(problems))
        deployed = self._directory.assemble(municipality_codes, indicio_codes, strip_codes)
        candidates = tuple(item for item in deployed if item.kind == "candidatos")
        indicios = tuple(item for item in deployed if item.kind == "indicios")
        strips = tuple(item for item in deployed if item.kind == "franjas")
        return AssembleResult(candidates, sum(item.files for item in deployed), indicios, strips)

    @staticmethod
    def _strip_problems(files: MunicipalPackageFiles) -> list[str]:
        return strip_package_set_problems(files)

    @staticmethod
    def _indicio_problems(files: MunicipalPackageFiles) -> list[str]:
        if files.index is None:
            return [f"{INDEX_FILE_NAME}: falta o no es un JSON legible"]
        found = [f"{INDEX_FILE_NAME}: {p}" for p in indicio_package_problems(files.index, "indice")]
        for name, document in sorted(files.documents.items()):
            if document is not None:
                found += [f"{name}: {p}" for p in indicio_package_problems(document, "paquete")]
        found += index_indicio_package_problems(files.index, files.documents)
        found += [
            f"{name}: pesa {size} bytes, por encima del tope de {INDICIO_PACKAGE_MAX_BYTES}"
            for name, size in sorted(files.sizes.items())
            if size > INDICIO_PACKAGE_MAX_BYTES
        ]
        found += AssembleBackofficeDeploymentUseCase._crossings_problems(files)
        return found

    @staticmethod
    def _crossings_problems(files: MunicipalPackageFiles) -> list[str]:
        """Barrera, tope y casación con el índice de `cruces.json` (#746, ADR 0131)."""
        name = INDICIO_CROSSINGS_FILE_NAME
        if files.crossings_state == "ausente":
            return []
        if files.crossings is None:
            return [f"{name}: no es un JSON legible"]
        found = [f"{name}: {p}" for p in indicio_crossings_problems(files.crossings)]
        if files.crossings_size > INDICIO_CROSSINGS_MAX_BYTES:
            found.append(
                f"{name}: pesa {files.crossings_size} bytes, por encima del tope de "
                f"{INDICIO_CROSSINGS_MAX_BYTES}"
            )
        if files.index is not None:
            found += crossings_index_problems(files.crossings, files.index)
        return found

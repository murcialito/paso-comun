"""Subir los paquetes de evidencia de los candidatos al repo privado (historia #652, hija B de
#649; ADR 0122).

Por municipio: valida con la misma barrera que `armar-backoffice`, arma el `.tar.gz`
reproducible, y si su sha256 no es el de la entrada vigente, publica la release con el adjunto,
escribe la procedencia y, el último, el catálogo (su `push` dispara el workflow del repo
privado, y para entonces el adjunto ya existe). Un fallo en un municipio no frena los demás.
Los mensajes llevan solo recuentos y textos fijos: nunca ids de candidato ni nombres de
fichero. Sin red propia (todo pasa por los ports), sin LLM y sin reloj (la fecha llega dada).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from parcel_intel.application.assemble_backoffice_deployment import candidate_package_problems
from parcel_intel.application.private_catalog_write import parse_blob, write_catalog
from parcel_intel.domain.package_upload import (
    CANDIDATE_PACKAGES,
    PackageUpload,
    UploadKind,
    build_package_upload,
    current_entry,
)
from parcel_intel.domain.private_catalog import PrivateCatalog, PrivateCatalogError
from parcel_intel.ports.backoffice_deployment import (
    BackofficeDeploymentDirectory,
    MunicipalPackageFiles,
)
from parcel_intel.ports.errors import PrivateDataStoreError
from parcel_intel.ports.package_archive import PackageArchiver
from parcel_intel.ports.private_data_publisher import PrivateDataPublisher

REASON_NO_PACKAGES = "no hay directorio de paquetes"
REASON_CATALOG = "el catálogo del repo privado no es válido"
REASON_LOCAL_IO = "no se pudo empaquetar"


@dataclass(frozen=True)
class MunicipalUpload:
    municipality_code: str
    status: str  # "subido", "sin_cambios" o "fallo"
    entry_id: str = ""
    packages: int = 0
    size_bytes: int = 0
    reason: str = ""


class UploadEvidencePackagesUseCase:
    def __init__(
        self,
        directory: BackofficeDeploymentDirectory,
        archiver: PackageArchiver,
        publisher: PrivateDataPublisher,
        packages_root: Path,
        work_dir: Path,
        *,
        kind: UploadKind = CANDIDATE_PACKAGES,
        validate: Callable[[str, MunicipalPackageFiles], list[str]] = candidate_package_problems,
        read: Callable[[str], MunicipalPackageFiles | None] | None = None,
        guard: Callable[[str, MunicipalPackageFiles], str | None] | None = None,
    ) -> None:
        """`kind`, `validate` y `read` eligen la fuente (historia #776: paquetes de franjas con
        la barrera de #774); por defecto, los paquetes de candidatos de #652."""
        self._kind = kind
        self._validate = validate
        self._guard = guard
        self._read = read if read is not None else directory.read_packages
        self._directory = directory
        self._archiver = archiver
        self._publisher = publisher
        self._packages_root = packages_root
        self._work_dir = work_dir

    def execute(
        self, municipality_codes: tuple[str, ...], *, day: date, commit: str, repository_url: str
    ) -> tuple[MunicipalUpload, ...]:
        """`PrivateDataUnavailable` (sin acceso) sale tal cual y corta el lote."""
        return tuple(self._upload(code, day, commit, repository_url) for code in municipality_codes)

    def _upload(self, code: str, day: date, commit: str, repository_url: str) -> MunicipalUpload:
        files = self._read(code)
        if files is None:
            return MunicipalUpload(code, "fallo", reason=REASON_NO_PACKAGES)
        problems = self._validate(code, files)
        reason = self._guard(code, files) if self._guard is not None and not problems else None
        if reason is not None:
            return MunicipalUpload(code, "fallo", reason=reason)
        if problems:
            return MunicipalUpload(
                code, "fallo", reason=f"{len(problems)} problemas en los paquetes"
            )
        target = self._work_dir / code / "adjunto.tar.gz"
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            sha256, size = self._archiver.archive(self._packages_root / code, target)
        except OSError:
            return MunicipalUpload(code, "fallo", reason=REASON_LOCAL_IO)
        packages = len(files.documents)
        try:
            blob = self._publisher.catalog_blob(self._kind.source)
            existing = parse_blob(self._kind, blob)
            previous = current_entry(existing, code)
            if previous is not None and previous.sha256 == sha256:
                return MunicipalUpload(code, "sin_cambios", previous.entry_id, packages, size)

            def build(latest: PrivateCatalog | None) -> PackageUpload:
                return build_package_upload(
                    existing=latest,
                    municipality_code=code,
                    day=day,
                    commit=commit,
                    repository_url=repository_url,
                    sha256=sha256,
                    size_bytes=size,
                    package_count=packages,
                    kind=self._kind,
                )

            upload = build(existing)
            asset = target.parent / upload.asset_name
            target.rename(asset)
            message = f"Paquetes de evidencia {code}: {upload.entry_id}"
            self._publisher.publish_release_asset(upload.entry_id, upload.asset_name, asset)
            self._publisher.commit_file(upload.provenance_path, upload.provenance, None, message)
            write_catalog(
                self._publisher,
                self._kind,
                municipality_code=code,
                sha256=sha256,
                blob=blob,
                upload=upload,
                build=build,
                message=message,
            )
        except PrivateCatalogError:
            return MunicipalUpload(code, "fallo", reason=REASON_CATALOG)
        except PrivateDataStoreError as error:
            return MunicipalUpload(code, "fallo", reason=error.reason)
        return MunicipalUpload(code, "subido", upload.entry_id, packages, size)

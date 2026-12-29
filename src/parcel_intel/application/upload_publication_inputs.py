"""Subir al repo privado la entrada de publicación de un municipio y la caché histórica
(historia #830, hija A de #823; ADR 0146).

Por municipio: comprueba que están los miembros obligatorios, copia los presentes a un
directorio de trabajo (espejo de `data/derived/`), escribe el manifiesto `entrada_publicacion@1`
con la huella de lo publicado y arma el `.tar.gz` reproducible. Si su sha256 no es el de la
entrada vigente, sigue el orden de `subir-paquetes`: release con el adjunto, procedencia y, el
último, el catálogo. Los mensajes llevan solo recuentos y textos fijos. Sin red propia (todo
pasa por los ports), sin LLM y sin reloj (la fecha llega dada).
"""

import shutil
from datetime import date
from pathlib import Path

from parcel_intel.application.private_catalog_write import parse_blob, write_catalog
from parcel_intel.application.upload_evidence_packages import MunicipalUpload
from parcel_intel.domain.package_upload import (
    PUBLICATION_HISTORIC,
    PUBLICATION_INPUTS,
    PackageUpload,
    UploadKind,
    build_package_upload,
    current_entry,
)
from parcel_intel.domain.private_catalog import PrivateCatalog, PrivateCatalogError
from parcel_intel.domain.republication import (
    MANIFEST_NAME,
    PublicationInputError,
    PublicationInputManifest,
    published_fingerprint,
    required_input_members,
)
from parcel_intel.ports.errors import PrivateDataStoreError
from parcel_intel.ports.package_archive import PackageArchiver
from parcel_intel.ports.private_data_publisher import PrivateDataPublisher
from parcel_intel.ports.publication_input import PublicationInputFiles

REASON_INCOMPLETE = "entrada incompleta"
REASON_PUBLISHED = "los ficheros publicados no son válidos"
REASON_CATALOG = "el catálogo del repo privado no es válido"
REASON_LOCAL_IO = "no se pudo empaquetar"
REASON_NO_HISTORIC = "no hay caché histórica"
HISTORIC_LABEL = "histórico"


def stage_publication_input(
    files: PublicationInputFiles,
    code: str,
    present: tuple[str, ...],
    staging: Path,
    day: date,
    commit: str,
) -> tuple[tuple[str, str, int], ...]:
    """Copia a `staging` los miembros presentes y escribe el manifiesto, como irían en la entrada
    (también lo usa el ensayo de `pasada-publicacion`, #1096)."""
    fingerprint = published_fingerprint(code, files.published_files(code))
    staging.mkdir(parents=True, exist_ok=True)
    members = files.copy_members(code, present, staging)
    manifest = PublicationInputManifest(code, commit, day, members, fingerprint)
    (staging / MANIFEST_NAME).write_bytes(manifest.to_json())
    return members


class UploadPublicationInputsUseCase:
    def __init__(
        self,
        files: PublicationInputFiles,
        archiver: PackageArchiver,
        publisher: PrivateDataPublisher,
        historic_root: Path,
        work_dir: Path,
    ) -> None:
        self._files = files
        self._archiver = archiver
        self._publisher = publisher
        self._historic_root = historic_root
        self._work_dir = work_dir

    def execute(
        self, municipality_codes: tuple[str, ...], *, day: date, commit: str, repository_url: str
    ) -> tuple[MunicipalUpload, ...]:
        """`PrivateDataUnavailable` (sin acceso) sale tal cual y corta el lote."""
        return tuple(self._upload(code, day, commit, repository_url) for code in municipality_codes)

    def execute_historic(self, *, day: date, commit: str, repository_url: str) -> MunicipalUpload:
        """Sube la caché histórica compartida (sin municipio, `municipality_code` vacío)."""
        count = self._files.historic_file_count()
        if count == 0:
            return MunicipalUpload(HISTORIC_LABEL, "fallo", reason=REASON_NO_HISTORIC)
        target = self._work_dir / "historico" / "adjunto.tar.gz"
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            sha256, size = self._archiver.archive(self._historic_root, target)
        except OSError:
            return MunicipalUpload(HISTORIC_LABEL, "fallo", reason=REASON_LOCAL_IO)
        return self._publish(
            HISTORIC_LABEL,
            None,
            PUBLICATION_HISTORIC,
            target,
            sha256,
            size,
            count,
            day,
            commit,
            repository_url,
        )

    def _upload(self, code: str, day: date, commit: str, repository_url: str) -> MunicipalUpload:
        present = self._files.present_members(code)
        if not set(required_input_members(code)) <= set(present):
            return MunicipalUpload(code, "fallo", reason=REASON_INCOMPLETE)
        staging = self._work_dir / code / "entrada"
        target = self._work_dir / code / "adjunto.tar.gz"
        try:
            members = stage_publication_input(self._files, code, present, staging, day, commit)
            sha256, size = self._archiver.archive(staging, target)
        except PublicationInputError:
            return MunicipalUpload(code, "fallo", reason=REASON_PUBLISHED)
        except OSError:
            return MunicipalUpload(code, "fallo", reason=REASON_LOCAL_IO)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        return self._publish(
            code,
            code,
            PUBLICATION_INPUTS,
            target,
            sha256,
            size,
            len(members) + 1,
            day,
            commit,
            repository_url,
        )

    def _publish(
        self,
        label: str,
        code: str | None,
        kind: UploadKind,
        target: Path,
        sha256: str,
        size: int,
        count: int,
        day: date,
        commit: str,
        repository_url: str,
    ) -> MunicipalUpload:
        try:
            blob = self._publisher.catalog_blob(kind.source)
            existing = parse_blob(kind, blob)
            previous = current_entry(existing, code)
            if previous is not None and previous.sha256 == sha256:
                return MunicipalUpload(label, "sin_cambios", previous.entry_id, count, size)

            def build(latest: PrivateCatalog | None) -> PackageUpload:
                return build_package_upload(
                    existing=latest,
                    municipality_code=code,
                    day=day,
                    commit=commit,
                    repository_url=repository_url,
                    sha256=sha256,
                    size_bytes=size,
                    package_count=count,
                    kind=kind,
                )

            upload = build(existing)
            asset = target.parent / upload.asset_name
            target.rename(asset)
            message = f"Entrada de publicación {label}: {upload.entry_id}"
            self._publisher.publish_release_asset(upload.entry_id, upload.asset_name, asset)
            self._publisher.commit_file(upload.provenance_path, upload.provenance, None, message)
            write_catalog(
                self._publisher,
                kind,
                municipality_code=code,
                sha256=sha256,
                blob=blob,
                upload=upload,
                build=build,
                message=message,
            )
        except PrivateCatalogError:
            return MunicipalUpload(label, "fallo", reason=REASON_CATALOG)
        except OSError:
            return MunicipalUpload(label, "fallo", reason=REASON_LOCAL_IO)
        except PrivateDataStoreError as error:
            return MunicipalUpload(label, "fallo", reason=error.reason)
        return MunicipalUpload(label, "subido", upload.entry_id, count, size)

"""Subir los cruces con infraestructura al repo privado (historia #748, ADR 0131 §4).

Por municipio: lee el fichero interno de #745 con el lector validado (`InfrastructureCrossing
Source`), y si su sha256 no es el de la entrada vigente, publica la release con el fichero como
adjunto (sin tar), escribe la procedencia y, el último, el catálogo `backoffice_cruces` (su
`push` dispara el workflow del repo privado, y para entonces el adjunto ya existe). Un fallo en
un municipio no frena los demás. Los mensajes llevan solo recuentos y textos fijos: nunca ids de
indicio, km ni rutas de `data/`. Misma pieza que `subir-paquetes`, parametrizada por fuente.
Sin red propia (todo pasa por los ports), sin LLM y sin reloj (la fecha llega dada).
"""

import hashlib
import shutil
from datetime import date
from pathlib import Path

from parcel_intel.application.private_catalog_write import parse_blob, write_catalog
from parcel_intel.application.upload_evidence_packages import MunicipalUpload
from parcel_intel.domain.infrastructure_crossing import CROSSINGS_OTHER_FORMAT
from parcel_intel.domain.package_upload import (
    INFRASTRUCTURE_CROSSINGS,
    PackageUpload,
    build_package_upload,
    current_entry,
)
from parcel_intel.domain.private_catalog import PrivateCatalog, PrivateCatalogError
from parcel_intel.ports.errors import InfrastructureCrossingFileError, PrivateDataStoreError
from parcel_intel.ports.infrastructure_crossing_store import InfrastructureCrossingSource
from parcel_intel.ports.private_data_publisher import PrivateDataPublisher

REASON_NO_FILE = "no hay fichero interno de cruces"
REASON_INVALID = "el fichero interno de cruces no es válido"
REASON_OTHER_FORMAT = (
    "el fichero interno de cruces es de otro formato; vuelve a ejecutar publicar-discrepancias"
)
REASON_CATALOG = "el catálogo del repo privado no es válido"
REASON_LOCAL_IO = "no se pudo preparar el fichero"
_KIND = INFRASTRUCTURE_CROSSINGS


class UploadInfrastructureCrossingsUseCase:
    def __init__(
        self,
        source: InfrastructureCrossingSource,
        publisher: PrivateDataPublisher,
        crossings_root: Path,
        work_dir: Path,
    ) -> None:
        self._source = source
        self._publisher = publisher
        self._crossings_root = crossings_root
        self._work_dir = work_dir

    def execute(
        self, municipality_codes: tuple[str, ...], *, day: date, commit: str, repository_url: str
    ) -> tuple[MunicipalUpload, ...]:
        """`PrivateDataUnavailable` (sin acceso) sale tal cual y corta el lote. En el resultado,
        `packages` es el número de cruces del fichero."""
        return tuple(self._upload(code, day, commit, repository_url) for code in municipality_codes)

    def _upload(self, code: str, day: date, commit: str, repository_url: str) -> MunicipalUpload:
        try:
            stored = self._source.read(code)
        except InfrastructureCrossingFileError as error:
            other = error.reason == CROSSINGS_OTHER_FORMAT
            return MunicipalUpload(
                code, "fallo", reason=REASON_OTHER_FORMAT if other else REASON_INVALID
            )
        if stored is None:
            return MunicipalUpload(code, "fallo", reason=REASON_NO_FILE)
        source_file = self._crossings_root / f"{code}.json"
        try:
            payload = source_file.read_bytes()
        except OSError:
            return MunicipalUpload(code, "fallo", reason=REASON_LOCAL_IO)
        sha256 = hashlib.sha256(payload).hexdigest()
        size = len(payload)
        crossings = len(stored.crossings)
        try:
            blob = self._publisher.catalog_blob(_KIND.source)
            existing = parse_blob(_KIND, blob)
            previous = current_entry(existing, code)
            if previous is not None and previous.sha256 == sha256:
                return MunicipalUpload(code, "sin_cambios", previous.entry_id, crossings, size)

            def build(latest: PrivateCatalog | None) -> PackageUpload:
                return build_package_upload(
                    existing=latest,
                    municipality_code=code,
                    day=day,
                    commit=commit,
                    repository_url=repository_url,
                    sha256=sha256,
                    size_bytes=size,
                    package_count=crossings,
                    kind=_KIND,
                )

            upload = build(existing)
            asset = self._work_dir / code / upload.asset_name
            asset.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source_file, asset)
            message = f"Cruces con infraestructura {code}: {upload.entry_id}"
            self._publisher.publish_release_asset(upload.entry_id, upload.asset_name, asset)
            self._publisher.commit_file(upload.provenance_path, upload.provenance, None, message)
            write_catalog(
                self._publisher,
                _KIND,
                municipality_code=code,
                sha256=sha256,
                blob=blob,
                upload=upload,
                build=build,
                message=message,
            )
        except PrivateCatalogError:
            return MunicipalUpload(code, "fallo", reason=REASON_CATALOG)
        except OSError:
            return MunicipalUpload(code, "fallo", reason=REASON_LOCAL_IO)
        except PrivateDataStoreError as error:
            return MunicipalUpload(code, "fallo", reason=error.reason)
        return MunicipalUpload(code, "subido", upload.entry_id, crossings, size)

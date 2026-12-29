"""Lo común a las tres subidas al repo privado sobre su catálogo (historias #652 y #1106)."""

from collections.abc import Callable

from parcel_intel.domain.package_upload import PackageUpload, UploadKind, current_entry
from parcel_intel.domain.private_catalog import CatalogDocument, PrivateCatalog, parse_catalog
from parcel_intel.ports.errors import PrivateDataWriteConflictError
from parcel_intel.ports.private_data_publisher import PrivateDataPublisher

MAX_ATTEMPTS = 3


def parse_blob(kind: UploadKind, blob: tuple[bytes, str] | None) -> PrivateCatalog | None:
    if blob is None:
        return None
    return parse_catalog(CatalogDocument(name=f"{kind.source}.json", content=blob[0]))


def write_catalog(
    publisher: PrivateDataPublisher,
    kind: UploadKind,
    *,
    municipality_code: str | None,
    sha256: str,
    blob: tuple[bytes, str] | None,
    upload: PackageUpload,
    build: Callable[[PrivateCatalog | None], PackageUpload],
    message: str,
) -> None:
    """Escribe el catálogo. Ante un conflicto lo vuelve a leer y reconstruye la entrada sobre lo
    leído, para no perder lo que otro haya escrito; al tercero deja salir el error."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            publisher.commit_file(
                kind.catalog_path, upload.catalog, None if blob is None else blob[1], message
            )
            return
        except PrivateDataWriteConflictError:
            if attempt == MAX_ATTEMPTS:
                raise
        blob = publisher.catalog_blob(kind.source)
        existing = parse_blob(kind, blob)
        current = current_entry(existing, municipality_code)
        if current is not None and current.sha256 == sha256:
            return
        upload = build(existing)

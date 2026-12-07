"""Entrada de catálogo y procedencia de los paquetes de evidencia subidos al repo privado
(historia #652, diseño de #649 §4).

Solo stdlib. Funciones puras: construyen la entrada de `catalogo/backoffice_paquetes.json`
y su procedencia, y devuelven el catálogo nuevo ya validado con `parse_catalog`. Nada lleva
`candidate_id`, nombres de fichero de paquete, referencias catastrales ni titularidad.
"""

import json
from dataclasses import dataclass, replace
from datetime import date
from typing import Final

from parcel_intel.domain.private_catalog import (
    PROVENANCE_ROOT,
    CatalogDocument,
    EntryLayout,
    GitFile,
    PrivateCatalog,
    PrivateCatalogEntry,
    ReleaseAsset,
    catalog_record,
    parse_catalog,
    parse_provenance,
)

PACKAGES_SOURCE: Final = "backoffice_paquetes"
CATALOG_PATH: Final = f"catalogo/{PACKAGES_SOURCE}.json"
CATALOG_SCHEMA: Final = 1
PACKAGES_PRODUCT: Final = "paquetes_evidencia"
PACKAGES_SCHEMA_NAME: Final = "paquete@2"
UPLOAD_COMMAND: Final = "datos-privados subir-paquetes"
DESTINATION_PREFIX: Final = "derived/backoffice/paquetes"
LICENSE_TEXT: Final = (
    "Obra transformada propia (paquete@2, ADR 0080); lo que deriva de Catastro está sujeto a "
    "la licencia INSPIRE de la DGC de 2016"
)
USE_RESTRICTIONS: Final = (
    "solo uso interno",
    "solo para desplegar el backoffice (ADR 0078)",
    "citar «Dirección General del Catastro» y la fecha de acceso en lo que derive de Catastro",
)
SHA8_LENGTH: Final = 8


@dataclass(frozen=True)
class PackageUpload:
    """Lo que hay que escribir en el repo privado para un municipio, ya validado."""

    entry_id: str
    asset_name: str
    provenance_path: str
    provenance: bytes
    catalog: bytes


def package_entry_id(municipality_code: str, day: date, sha256: str) -> str:
    return (
        f"backoffice-paquetes-{municipality_code}-{day.strftime('%Y%m%d')}-{sha256[:SHA8_LENGTH]}"
    )


def provenance_path(entry_id: str) -> str:
    return f"{PROVENANCE_ROOT}/{PACKAGES_SOURCE}/{entry_id}.procedencia.json"


def current_entry(
    catalog: PrivateCatalog | None, municipality_code: str
) -> PrivateCatalogEntry | None:
    """La entrada vigente (sin `sustituido_por`) del municipio, si la hay."""
    if catalog is None:
        return None
    for entry in catalog.entries:
        if entry.municipality_code == municipality_code and entry.replaced_by is None:
            return entry
    return None


def _json_bytes(document: object) -> bytes:
    return (json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(
        "utf-8"
    )


def build_package_upload(
    *,
    existing: PrivateCatalog | None,
    municipality_code: str,
    day: date,
    commit: str,
    repository_url: str,
    sha256: str,
    size_bytes: int,
    package_count: int,
) -> PackageUpload:
    """Entrada, procedencia y catálogo nuevo del municipio. La entrada vigente anterior del
    municipio pasa a `sustituido_por` la nueva. `PrivateCatalogError` si lo resultante no
    valida (nunca con valores)."""
    entry_id = package_entry_id(municipality_code, day, sha256)
    asset_name = f"{entry_id}.tar.gz"
    path = provenance_path(entry_id)
    entry = PrivateCatalogEntry(
        entry_id=entry_id,
        source=PACKAGES_SOURCE,
        url=f"{repository_url}/tree/{commit}",
        downloaded_on=day,
        license=LICENSE_TEXT,
        use_restrictions=USE_RESTRICTIONS,
        sha256=sha256,
        size_bytes=size_bytes,
        storage=ReleaseAsset(tag=entry_id, asset=asset_name),
        layout=EntryLayout.TAR,
        destination=f"{DESTINATION_PREFIX}/{municipality_code}",
        provenance=GitFile(path=path),
        product=PACKAGES_PRODUCT,
        municipality_code=municipality_code,
    )
    previous = current_entry(existing, municipality_code)
    kept = list(existing.entries) if existing is not None else []
    if previous is not None:
        kept = [replace(item, replaced_by=entry_id) if item is previous else item for item in kept]
    records = [catalog_record(item) for item in [*kept, entry]]
    catalog_bytes = _json_bytes(
        {"esquema": CATALOG_SCHEMA, "fuente": PACKAGES_SOURCE, "entradas": records}
    )
    parse_catalog(CatalogDocument(name=f"{PACKAGES_SOURCE}.json", content=catalog_bytes))
    provenance = _json_bytes(
        {
            "fuente": PACKAGES_SOURCE,
            "id": entry_id,
            "comando": UPLOAD_COMMAND,
            "commit_publico": commit,
            "fecha": day.isoformat(),
            "sha256": sha256,
            "tamano_bytes": size_bytes,
            "paquetes": package_count,
            "esquema_paquete": PACKAGES_SCHEMA_NAME,
            "municipio_ine": municipality_code,
        }
    )
    parse_provenance(entry_id, provenance)
    return PackageUpload(entry_id, asset_name, path, provenance, catalog_bytes)

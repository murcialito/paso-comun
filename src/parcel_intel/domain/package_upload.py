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
CROSSINGS_SOURCE: Final = "backoffice_cruces"
CATALOG_PATH: Final = f"catalogo/{PACKAGES_SOURCE}.json"
CATALOG_SCHEMA: Final = 1
PACKAGES_PRODUCT: Final = "paquetes_evidencia"
PACKAGES_SCHEMA_NAME: Final = "paquete@2"
UPLOAD_COMMAND: Final = "datos-privados subir-paquetes"
DESTINATION_PREFIX: Final = "derived/backoffice/paquetes"
STRIPS_SOURCE: Final = "backoffice_franjas"
STRIPS_DESTINATION_PREFIX: Final = "derived/backoffice/paquetes_franjas"
CROSSINGS_DESTINATION_PREFIX: Final = "derived/backoffice/cruces_infraestructura"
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
SCOPE_MUNICIPALITY: Final = "municipio"
SCOPE_ALL: Final = "todo"
PUBLICATIONS_SOURCE: Final = "publicacion_entradas"
PUBLICATION_HISTORIC_SOURCE: Final = "publicacion_historico"


@dataclass(frozen=True)
class UploadKind:
    """Qué se sube y cómo se cataloga: lo único que cambia entre los paquetes de candidatos y
    los cruces con infraestructura (historia #748, ADR 0131 §4)."""

    source: str
    product: str
    schema_name: str
    destination_prefix: str
    layout: EntryLayout
    license_text: str
    use_restrictions: tuple[str, ...]
    command: str
    id_prefix: str
    count_key: str
    schema_key: str
    scope: str = SCOPE_MUNICIPALITY  # SCOPE_ALL: una entrada sin `municipio_ine` (#830)

    @property
    def catalog_path(self) -> str:
        return f"catalogo/{self.source}.json"

    def destination(self, municipality_code: str | None) -> str:
        if self.scope == SCOPE_ALL or municipality_code is None:
            return self.destination_prefix
        suffix = ".json" if self.layout is EntryLayout.FILE else ""
        return f"{self.destination_prefix}/{municipality_code}{suffix}"

    @property
    def asset_suffix(self) -> str:
        return ".json" if self.layout is EntryLayout.FILE else ".tar.gz"


CANDIDATE_PACKAGES: Final = UploadKind(
    source=PACKAGES_SOURCE,
    product=PACKAGES_PRODUCT,
    schema_name=PACKAGES_SCHEMA_NAME,
    destination_prefix=DESTINATION_PREFIX,
    layout=EntryLayout.TAR,
    license_text=LICENSE_TEXT,
    use_restrictions=USE_RESTRICTIONS,
    command=UPLOAD_COMMAND,
    id_prefix="backoffice-paquetes",
    count_key="paquetes",
    schema_key="esquema_paquete",
)
INFRASTRUCTURE_CROSSINGS: Final = UploadKind(
    source=CROSSINGS_SOURCE,
    product="cruces_infraestructura",
    schema_name="cruces_infraestructura@2",
    destination_prefix=CROSSINGS_DESTINATION_PREFIX,
    layout=EntryLayout.FILE,
    license_text=(
        "Obra transformada propia (cruces_infraestructura@2, ADR 0131); lo que deriva de "
        "Catastro está sujeto a la licencia INSPIRE de la DGC de 2016"
    ),
    use_restrictions=USE_RESTRICTIONS,
    command="datos-privados subir-cruces",
    id_prefix="backoffice-cruces",
    count_key="cruces",
    schema_key="esquema_cruces",
)
STRIP_PACKAGES: Final = UploadKind(
    source=STRIPS_SOURCE,
    product="paquetes_franjas",
    schema_name="paquete_franja@1",
    destination_prefix=STRIPS_DESTINATION_PREFIX,
    layout=EntryLayout.TAR,
    license_text=(
        "Obra transformada propia (paquete_franja@1, ADR 0135); lo que deriva de Catastro "
        "está sujeto a la licencia INSPIRE de la DGC de 2016"
    ),
    use_restrictions=USE_RESTRICTIONS,
    command="datos-privados subir-paquetes --fuente franjas",
    id_prefix="backoffice-franjas",
    count_key="paquetes",
    schema_key="esquema_paquete",
)
REVIEW_PACKAGES_SOURCE: Final = "backoffice_paquetes_revision"
REVIEW_PACKAGES: Final = UploadKind(
    source=REVIEW_PACKAGES_SOURCE,
    product="paquetes_indicios_revision",
    schema_name="paquete_indicio@1",
    destination_prefix="derived/backoffice/paquetes_indicios_revision",
    layout=EntryLayout.TAR,
    license_text=(
        "Obra transformada propia (paquete_indicio@1, ADR 0107 §8); deriva de capas públicas "
        "con la licencia que cita cada paquete"
    ),
    use_restrictions=("solo uso interno", "solo para desplegar el backoffice (ADR 0078)"),
    command="datos-privados subir-paquetes-revision",
    id_prefix="backoffice-paquetes-revision",
    count_key="paquetes",
    schema_key="esquema_paquete",
)
"""Paquetes de indicios de una tanda en `revision` (#989, ADR 0168): solo para que el despliegue
horario del backoffice los incluya; nada llega a `site/` ni a `curated/`."""
PUBLICATION_INPUTS: Final = UploadKind(
    source=PUBLICATIONS_SOURCE,
    product="entrada_publicacion",
    schema_name="entrada_publicacion@1",
    destination_prefix="derived/publicacion_entrada",
    layout=EntryLayout.TAR,
    license_text=(
        "Obra transformada propia (entrada_publicacion@1, ADR 0146); lo que deriva de Catastro "
        "está sujeto a la licencia INSPIRE de la DGC de 2016 (uso interno); IGN e IDEM bajo "
        "CC BY 4.0 y Callejero de la Comunidad de Madrid bajo CC BY 4.0"
    ),
    use_restrictions=(
        "solo uso interno",
        "entrada de la republicación automática (ADR 0146)",
        "citar «Dirección General del Catastro» y la fecha de acceso en lo que derive de Catastro",
    ),
    command="datos-privados subir-entrada-publicacion",
    id_prefix="publicacion-entrada",
    count_key="miembros",
    schema_key="esquema_entrada",
)
PUBLICATION_HISTORIC: Final = UploadKind(
    source=PUBLICATION_HISTORIC_SOURCE,
    product="cache_historica_publicacion",
    schema_name="cache_ign_planimetrias@1",
    destination_prefix="raw/ign_planimetrias",
    layout=EntryLayout.TAR,
    license_text="Instituto Geográfico Nacional, CC BY 4.0 (imágenes de planimetrías históricas)",
    use_restrictions=(
        "solo uso interno",
        "caché de la republicación automática (ADR 0146)",
        "citar «Instituto Geográfico Nacional» en lo que derive de ella",
    ),
    command="datos-privados subir-entrada-publicacion --historico",
    id_prefix="publicacion-historico",
    count_key="ficheros",
    schema_key="esquema_cache",
    scope=SCOPE_ALL,
)


@dataclass(frozen=True)
class PackageUpload:
    """Lo que hay que escribir en el repo privado para un municipio, ya validado."""

    entry_id: str
    asset_name: str
    provenance_path: str
    provenance: bytes
    catalog: bytes


def package_entry_id(
    municipality_code: str | None,
    day: date,
    sha256: str,
    kind: UploadKind = CANDIDATE_PACKAGES,
) -> str:
    stamp = f"{day.strftime('%Y%m%d')}-{sha256[:SHA8_LENGTH]}"
    if kind.scope == SCOPE_ALL or municipality_code is None:
        return f"{kind.id_prefix}-{stamp}"
    return f"{kind.id_prefix}-{municipality_code}-{stamp}"


def provenance_path(entry_id: str, kind: UploadKind = CANDIDATE_PACKAGES) -> str:
    return f"{PROVENANCE_ROOT}/{kind.source}/{entry_id}.procedencia.json"


def current_entry(
    catalog: PrivateCatalog | None, municipality_code: str | None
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
    municipality_code: str | None,
    day: date,
    commit: str,
    repository_url: str,
    sha256: str,
    size_bytes: int,
    package_count: int,
    kind: UploadKind = CANDIDATE_PACKAGES,
) -> PackageUpload:
    """Entrada, procedencia y catálogo nuevo del municipio. La entrada vigente anterior del
    municipio pasa a `sustituido_por` la nueva. `PrivateCatalogError` si lo resultante no
    valida (nunca con valores)."""
    if kind.scope == SCOPE_ALL:
        municipality_code = None
    entry_id = package_entry_id(municipality_code, day, sha256, kind)
    asset_name = f"{entry_id}{kind.asset_suffix}"
    path = provenance_path(entry_id, kind)
    entry = PrivateCatalogEntry(
        entry_id=entry_id,
        source=kind.source,
        url=f"{repository_url}/tree/{commit}",
        downloaded_on=day,
        license=kind.license_text,
        use_restrictions=kind.use_restrictions,
        sha256=sha256,
        size_bytes=size_bytes,
        storage=ReleaseAsset(tag=entry_id, asset=asset_name),
        layout=kind.layout,
        destination=kind.destination(municipality_code),
        provenance=GitFile(path=path),
        product=kind.product,
        municipality_code=municipality_code,
    )
    previous = current_entry(existing, municipality_code)
    kept = list(existing.entries) if existing is not None else []
    if previous is not None:
        kept = [replace(item, replaced_by=entry_id) if item is previous else item for item in kept]
    records = [catalog_record(item) for item in [*kept, entry]]
    catalog_bytes = _json_bytes(
        {"esquema": CATALOG_SCHEMA, "fuente": kind.source, "entradas": records}
    )
    parse_catalog(CatalogDocument(name=f"{kind.source}.json", content=catalog_bytes))
    document: dict[str, object] = {
        "fuente": kind.source,
        "id": entry_id,
        "comando": kind.command,
        "commit_publico": commit,
        "fecha": day.isoformat(),
        "sha256": sha256,
        "tamano_bytes": size_bytes,
        kind.count_key: package_count,
        kind.schema_key: kind.schema_name,
    }
    if municipality_code is not None:
        document["municipio_ine"] = municipality_code
    provenance = _json_bytes(document)
    parse_provenance(entry_id, provenance)
    return PackageUpload(entry_id, asset_name, path, provenance, catalog_bytes)

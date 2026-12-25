"""Tests del dominio de la subida de paquetes (historia #652)."""

import json
from datetime import date

import pytest

from parcel_intel.domain.package_upload import (
    CATALOG_PATH,
    build_package_upload,
    current_entry,
    package_entry_id,
    provenance_path,
)
from parcel_intel.domain.private_catalog import (
    CatalogDocument,
    PrivateCatalogError,
    parse_catalog,
    validate_catalog_set,
)

DAY = date(2026, 12, 7)
SHA_A = "a" * 64
SHA_B = "b" * 64
COMMIT = "c" * 40
REPO_URL = "https://github.com/murcialito/paso-comun"


def _build(existing, sha: str = SHA_A, code: str = "28043"):  # type: ignore[no-untyped-def]
    return build_package_upload(
        existing=existing,
        municipality_code=code,
        day=DAY,
        commit=COMMIT,
        repository_url=REPO_URL,
        sha256=sha,
        size_bytes=123,
        package_count=4,
    )


def test_id_y_rutas() -> None:
    assert package_entry_id("28043", DAY, SHA_A) == "backoffice-paquetes-28043-20261207-aaaaaaaa"
    assert provenance_path("x-1") == "procedencia/backoffice_paquetes/x-1.procedencia.json"
    assert CATALOG_PATH == "catalogo/backoffice_paquetes.json"


def test_catalogo_nuevo_valida_y_la_procedencia_solo_lleva_recuentos() -> None:
    upload = _build(None)
    catalog = parse_catalog(CatalogDocument("backoffice_paquetes.json", upload.catalog))
    (entry,) = catalog.entries
    assert entry.entry_id == upload.entry_id and entry.size_bytes == 123
    provenance = json.loads(upload.provenance)
    assert provenance["paquetes"] == 4 and provenance["commit_publico"] == COMMIT
    assert set(provenance) == {
        "fuente",
        "id",
        "comando",
        "commit_publico",
        "fecha",
        "sha256",
        "tamano_bytes",
        "paquetes",
        "esquema_paquete",
        "municipio_ine",
    }


def test_version_nueva_sustituye_solo_a_la_vigente_de_su_municipio() -> None:
    first = _build(None, SHA_A, "28043")
    catalog = parse_catalog(CatalogDocument("backoffice_paquetes.json", first.catalog))
    other = _build(catalog, SHA_A, "28044")
    catalog = parse_catalog(CatalogDocument("backoffice_paquetes.json", other.catalog))
    second = _build(catalog, SHA_B, "28043")
    final = parse_catalog(CatalogDocument("backoffice_paquetes.json", second.catalog))
    by_id = {e.entry_id: e for e in final.entries}
    assert by_id[first.entry_id].replaced_by == second.entry_id
    assert by_id[other.entry_id].replaced_by is None
    current = current_entry(final, "28043")
    assert current is not None and current.entry_id == second.entry_id
    assert current_entry(None, "28043") is None


def test_mismo_dia_y_sha_repetido_no_pasa_la_validacion_del_conjunto() -> None:
    """Un id repetido lo rechaza `validate_catalog_set` (el comando ya da «sin cambios»)."""
    first = _build(None)
    catalog = parse_catalog(CatalogDocument("backoffice_paquetes.json", first.catalog))
    twin = _build(catalog)
    assert twin.entry_id == first.entry_id
    document = CatalogDocument("backoffice_paquetes.json", twin.catalog)
    with pytest.raises(PrivateCatalogError):
        validate_catalog_set([parse_catalog(document)])


def test_ambito_todo_no_lleva_municipio_ni_en_id_ni_en_catalogo_ni_en_procedencia() -> None:
    from parcel_intel.domain.package_upload import PUBLICATION_HISTORIC

    upload = build_package_upload(
        existing=None,
        municipality_code="28043",  # se ignora: la caché histórica es de todo el ámbito
        day=DAY,
        commit=COMMIT,
        repository_url=REPO_URL,
        sha256=SHA_A,
        size_bytes=9,
        package_count=52,
        kind=PUBLICATION_HISTORIC,
    )
    assert upload.entry_id == "publicacion-historico-20261207-aaaaaaaa"
    catalog = parse_catalog(CatalogDocument("publicacion_historico.json", upload.catalog))
    (entry,) = catalog.entries
    assert entry.municipality_code is None
    assert entry.destination == "raw/ign_planimetrias"
    assert "municipio_ine" not in json.loads(upload.provenance)
    assert "28043" not in upload.entry_id + upload.catalog.decode()
    newer = build_package_upload(
        existing=catalog,
        municipality_code=None,
        day=DAY,
        commit=COMMIT,
        repository_url=REPO_URL,
        sha256=SHA_B,
        size_bytes=9,
        package_count=53,
        kind=PUBLICATION_HISTORIC,
    )
    assert newer.catalog.count(b"sustituido_por") == 1


def test_los_paquetes_en_revision_tienen_su_fuente_y_destino() -> None:
    from parcel_intel.domain.package_upload import REVIEW_PACKAGES

    assert REVIEW_PACKAGES.source == "backoffice_paquetes_revision"
    assert REVIEW_PACKAGES.catalog_path == "catalogo/backoffice_paquetes_revision.json"
    assert (
        REVIEW_PACKAGES.destination("28900")
        == "derived/backoffice/paquetes_indicios_revision/28900"
    )
    assert "solo uso interno" in REVIEW_PACKAGES.use_restrictions

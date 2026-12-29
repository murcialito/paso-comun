"""Doble del publicador de datos privados (historia #652). Registra cada llamada, guarda lo
publicado en memoria y puede fallar en una llamada concreta. Ninguno lanza `gh`."""

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from parcel_intel.ports.errors import PrivateDataStoreError, PrivateDataUnavailable


@dataclass
class FakePrivateDataPublisher:
    catalog: bytes | None = None
    blob: str = "blob-inicial"
    existing_tags: set[str] = field(default_factory=set)
    fail_on: str | None = None  # "catalog_blob", "release", "provenance" o "catalog"
    unavailable: bool = False
    calls: list[str] = field(default_factory=list)
    assets: dict[str, bytes] = field(default_factory=dict)
    files: dict[str, bytes] = field(default_factory=dict)
    expected_blobs: list[str | None] = field(default_factory=list)

    def _maybe_fail(self, name: str) -> None:
        if self.unavailable:
            raise PrivateDataUnavailable()
        if self.fail_on == name:
            raise PrivateDataStoreError("fallo simulado")

    def catalog_blob(self, source: str) -> tuple[bytes, str] | None:
        self.calls.append("catalog_blob")
        self._maybe_fail("catalog_blob")
        if self.catalog is None:
            return None
        return self.catalog, self.blob

    def publish_release_asset(self, tag: str, asset_name: str, payload: Path) -> None:
        self.calls.append("release")
        self._maybe_fail("release")
        key = f"{tag}/{asset_name}"
        if tag in self.existing_tags:
            if self.assets.get(key) != payload.read_bytes():
                raise PrivateDataStoreError("la etiqueta de la release ya existe")
            return
        self.assets[key] = payload.read_bytes()
        self.existing_tags.add(tag)

    def commit_file(
        self, path: str, content: bytes, expected_blob: str | None, message: str
    ) -> None:
        is_catalog = path.startswith("catalogo/")
        name = "catalog" if is_catalog else "provenance"
        self.calls.append(name)
        self._maybe_fail(name)
        self.expected_blobs.append(expected_blob)
        if is_catalog:
            if expected_blob != (self.blob if self.catalog is not None else None):
                raise PrivateDataStoreError("el blob del catálogo cambió")
            self.catalog = content
            self.blob = hashlib.sha1(content).hexdigest()  # noqa: S324 (solo un id de doble)
        else:
            self.files[path] = content

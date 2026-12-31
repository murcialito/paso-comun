"""Ports de `publicar-metadatos-sitio` (historia #1134, ADR 0183)."""

from collections.abc import Mapping
from typing import Protocol

from parcel_intel.domain.site_metadata import SiteMetadataInput


class SiteMetadataFileError(Exception):
    def __init__(self, location: str, detail: str) -> None:
        super().__init__(f"{location}: {detail}")
        self.location = location
        self.detail = detail


class SiteMetadataSource(Protocol):
    def load(self) -> SiteMetadataInput:
        """Lee `datos/indice.json`, recorre los `*.html` de `site/` y lee `index.html`;
        lanza `SiteMetadataFileError`."""
        ...


class SiteMetadataSink(Protocol):
    def write_all(self, files: Mapping[str, str]) -> None:
        """Escribe `sitemap.xml`, `llms.txt` e `index.html` (rutas relativas a `site/`)."""
        ...

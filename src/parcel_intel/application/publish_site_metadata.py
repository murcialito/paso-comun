"""Caso de uso `publicar-metadatos-sitio` (historia #1134, ADR 0183)."""

from collections.abc import Mapping
from dataclasses import dataclass

from parcel_intel.domain.site_metadata import (
    SITE_METADATA_TEXT_VALIDATION_HASH,
    InvalidSiteMetadataError,
    compute_text_hash,
    render_site_metadata,
)
from parcel_intel.ports.site_metadata import SiteMetadataSink, SiteMetadataSource


@dataclass(frozen=True)
class RenderedSiteMetadata:
    files: Mapping[str, str]
    municipality_count: int
    page_count: int


class PublishSiteMetadataUseCase:
    def __init__(self, source: SiteMetadataSource, sink: SiteMetadataSink) -> None:
        self._source = source
        self._sink = sink

    def render(self) -> RenderedSiteMetadata:
        """Lo que se publicaría, sin escribir nada."""
        if compute_text_hash() != SITE_METADATA_TEXT_VALIDATION_HASH:
            raise InvalidSiteMetadataError(
                "textos fijos", "la marca de validación no es la vigente"
            )
        data = self._source.load()
        files = render_site_metadata(data)
        return RenderedSiteMetadata(
            files=files,
            municipality_count=len(data.municipalities),
            page_count=files["sitemap.xml"].count("<loc>"),
        )

    def execute(self) -> RenderedSiteMetadata:
        rendered = self.render()
        self._sink.write_all(rendered.files)
        return rendered

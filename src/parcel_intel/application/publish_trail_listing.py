"""Caso de uso `publicar-pagina-vias` (historia #1132, ADR 0182): «Las vías» por municipio."""

from collections.abc import Mapping
from dataclasses import dataclass

from parcel_intel.domain.trail_listing import InvalidTrailListingError, build_trail_listing
from parcel_intel.domain.trail_listing_page import (
    TRAIL_LISTING_TEXT_VALIDATION_HASH,
    compute_text_hash,
    render_trail_listing_pages,
)
from parcel_intel.ports.trail_listing import TrailListingPageSink, TrailListingSource


@dataclass(frozen=True)
class RenderedTrailListing:
    pages: Mapping[str, str]
    municipality_count: int
    trail_count: int


class PublishTrailListingUseCase:
    def __init__(self, source: TrailListingSource, sink: TrailListingPageSink) -> None:
        self._source = source
        self._sink = sink

    def render(self) -> RenderedTrailListing:
        """Las páginas que se publicarían, sin escribir nada."""
        if compute_text_hash() != TRAIL_LISTING_TEXT_VALIDATION_HASH:
            raise InvalidTrailListingError(
                "textos fijos", "la marca de validación no es la vigente"
            )
        listing = build_trail_listing(self._source.load())
        return RenderedTrailListing(
            pages=render_trail_listing_pages(listing),
            municipality_count=len(listing.municipalities),
            trail_count=listing.trail_count,
        )

    def execute(self) -> RenderedTrailListing:
        rendered = self.render()
        self._sink.replace_all(rendered.pages)
        return rendered

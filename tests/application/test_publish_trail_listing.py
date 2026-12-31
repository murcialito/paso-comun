"""Caso de uso `publicar-pagina-vias` (historia #1132, ADR 0182)."""

from collections.abc import Mapping

import pytest

from parcel_intel.application import publish_trail_listing
from parcel_intel.application.publish_trail_listing import PublishTrailListingUseCase
from parcel_intel.domain.trail_listing import (
    FEATURED_TRAIL_IDS,
    InvalidTrailListingError,
    PublishedTrailPiece,
    PublishedTrailSummary,
    TrailListingInput,
)


class _Source:
    def load(self) -> TrailListingInput:
        trails = tuple(
            PublishedTrailSummary(
                i,
                f"Vía {i}",
                "Vereda",
                ("28001",),
                1000.0,
                (PublishedTrailPiece("2800001", "28001", False, 1.0),),
            )
            for i in FEATURED_TRAIL_IDS
        )
        return TrailListingInput(trails, {"28001": "Valle"}, frozenset(FEATURED_TRAIL_IDS))


class _Sink:
    def __init__(self) -> None:
        self.calls: list[Mapping[str, str]] = []

    def replace_all(self, pages: Mapping[str, str]) -> None:
        self.calls.append(pages)


def test_render_no_escribe_y_execute_escribe_una_vez() -> None:
    sink = _Sink()
    use_case = PublishTrailListingUseCase(_Source(), sink)
    rendered = use_case.render()
    assert sink.calls == []
    assert set(rendered.pages) == {"index.html", "28001/index.html"}
    assert (rendered.municipality_count, rendered.trail_count) == (1, 2)
    assert use_case.execute() == rendered
    assert sink.calls == [rendered.pages]


def test_marca_no_vigente_no_escribe(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(publish_trail_listing, "TRAIL_LISTING_TEXT_VALIDATION_HASH", "0" * 64)
    sink = _Sink()
    with pytest.raises(InvalidTrailListingError, match="no es la vigente"):
        PublishTrailListingUseCase(_Source(), sink).execute()
    assert sink.calls == []

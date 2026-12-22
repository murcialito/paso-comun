from datetime import date

import pytest

from parcel_intel.application.build_inventory_request_page import (
    BuildInventoryRequestPageUseCase,
)
from parcel_intel.domain.inventory_request_template import (
    LegalReview,
    TextModifiedAfterReviewError,
    text_hash,
)


class _Source:
    def __init__(self, review: LegalReview | None) -> None:
        self._review = review

    def load(self) -> LegalReview | None:
        return self._review


class _Sink:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def publish(self) -> str:
        self.calls.append("publish")
        return "p.html"

    def withdraw(self) -> None:
        self.calls.append("withdraw")


def _run(review: LegalReview | None) -> tuple[str | None, list[str]]:
    sink = _Sink()
    return BuildInventoryRequestPageUseCase(_Source(review), sink).execute(), sink.calls


def test_sin_revision_no_publica_y_retira() -> None:
    assert _run(None) == (None, ["withdraw"])
    assert _run(LegalReview(False, date(2026, 1, 1), text_hash())) == (None, ["withdraw"])


def test_revisado_con_huella_vigente_publica() -> None:
    assert _run(LegalReview(True, date(2026, 1, 1), text_hash())) == ("p.html", ["publish"])


def test_huella_distinta_falla_sin_publicar() -> None:
    sink = _Sink()
    use_case = BuildInventoryRequestPageUseCase(
        _Source(LegalReview(True, date(2026, 1, 1), "f" * 64)), sink
    )
    with pytest.raises(TextModifiedAfterReviewError):
        use_case.execute()
    assert sink.calls == ["withdraw"]

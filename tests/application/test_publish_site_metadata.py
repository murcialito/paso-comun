from collections.abc import Mapping

import pytest

from parcel_intel.application.publish_site_metadata import PublishSiteMetadataUseCase
from parcel_intel.domain import site_metadata as sm


class _Source:
    def load(self) -> sm.SiteMetadataInput:
        return sm.SiteMetadataInput(
            municipalities=(sm.CoveredMunicipality("28001", "Uno"),),
            pages=(sm.SitePage("index.html", False),),
            index_html=f"<head>{sm.BLOCK_START}\n{sm.BLOCK_END}</head>",
        )


class _Sink:
    def __init__(self) -> None:
        self.files: Mapping[str, str] | None = None

    def write_all(self, files: Mapping[str, str]) -> None:
        self.files = files


def test_execute_escribe_los_tres_ficheros() -> None:
    sink = _Sink()
    result = PublishSiteMetadataUseCase(_Source(), sink).execute()
    assert sink.files is not None
    assert set(sink.files) == {"sitemap.xml", "llms.txt", "index.html"}
    assert (result.municipality_count, result.page_count) == (1, 1)


def test_sin_marca_vigente_no_escribe(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sm, "TEXTS", {**sm.TEXTS, "web_nombre": "Otro"})
    sink = _Sink()
    with pytest.raises(sm.InvalidSiteMetadataError):
        PublishSiteMetadataUseCase(_Source(), sink).execute()
    assert sink.files is None

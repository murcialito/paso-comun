import shutil
from pathlib import Path

import pytest

from parcel_intel.adapters.published_layers.site_metadata_files import (
    PublishedSiteFiles,
    SiteRootFiles,
)
from parcel_intel.ports.site_metadata import SiteMetadataFileError

SITE = Path(__file__).parents[1] / "fixtures" / "site_metadata" / "site"


def test_load_lee_indice_paginas_y_noindex() -> None:
    data = PublishedSiteFiles(SITE).load()
    assert [m.ine for m in data.municipalities] == ["28002", "28001"]
    assert {p.path: p.noindex for p in data.pages} == {
        "conoce/index.html": False,
        "divulgacion/vieja.html": True,
        "index.html": False,
        "vias/28001/index.html": False,
    }


@pytest.mark.parametrize("content", [None, "{", '{"municipios": [{"ine": 1}]}'])
def test_indice_que_no_vale(tmp_path: Path, content: str | None) -> None:
    site = tmp_path / "site"
    shutil.copytree(SITE, site)
    index = site / "datos" / "indice.json"
    index.unlink() if content is None else index.write_text(content, encoding="utf-8")
    with pytest.raises(SiteMetadataFileError) as error:
        PublishedSiteFiles(site).load()
    assert error.value.location == "indice.json"


def test_write_all_no_cambia_nada_si_falla_un_temporal(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("viejo", encoding="utf-8")
    (tmp_path / ".b.txt.tmp").mkdir()
    with pytest.raises(OSError):
        SiteRootFiles(tmp_path).write_all({"a.txt": "nuevo", "b.txt": "nuevo"})
    assert (tmp_path / "a.txt").read_text(encoding="utf-8") == "viejo"
    assert not (tmp_path / ".a.txt.tmp").exists()

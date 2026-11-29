from pathlib import Path

import pytest

from parcel_intel.adapters.sigpac.adapter import SigpacEnclosureAdapter
from parcel_intel.adapters.sigpac.client import SERVICE_FEED_URL
from parcel_intel.domain.provenance import Redistribution
from parcel_intel.domain.sigpac_enclosure import SIGPAC_LICENSE
from parcel_intel.ports.errors import SigpacFormatError, SigpacSourceUnavailableError
from tests.fixtures.sigpac.servidor import ZIP_URL, FakeIdem, fetcher, resources


def test_capa_con_procedencia_interna_y_nombre_del_feed(tmp_path: Path) -> None:
    layer = SigpacEnclosureAdapter(
        fetcher(tmp_path, FakeIdem(resources()))
    ).get_municipal_enclosures("28043")
    assert layer.name == "COLMENAR DE OREJA"
    assert layer.provenance.redistribution is Redistribution.INTERNAL_ONLY
    assert layer.provenance.license == SIGPAC_LICENSE
    assert layer.provenance.url == ZIP_URL.format("28043")
    assert layer.data_date == "2025-12-15T15:00:00Z"
    assert len(layer.enclosures) == 8 and len(layer.discarded) == 3


def test_un_html_de_error_en_lugar_del_zip_no_entra_en_la_cache(tmp_path: Path) -> None:
    served = resources(b"<html>Error 503</html>")
    with pytest.raises(SigpacFormatError, match="no es un ZIP"):
        SigpacEnclosureAdapter(fetcher(tmp_path, FakeIdem(served))).get_municipal_enclosures(
            "28043"
        )
    with pytest.raises(SigpacSourceUnavailableError, match="ZIP"):
        SigpacEnclosureAdapter(
            fetcher(tmp_path, FakeIdem({}), offline=True)
        ).get_municipal_enclosures("28043")


def test_un_feed_html_no_entra_en_la_cache(tmp_path: Path) -> None:
    served = resources()
    served[SERVICE_FEED_URL] = b"<html>mantenimiento</html>"
    with pytest.raises(ValueError, match="no es XML|no es un feed"):
        SigpacEnclosureAdapter(fetcher(tmp_path, FakeIdem(served))).get_municipal_enclosures(
            "28043"
        )
    assert not list(tmp_path.rglob("*.json"))


def test_codigo_no_valido(tmp_path: Path) -> None:
    fake = FakeIdem({})
    with pytest.raises(ValueError, match="5 dígitos"):
        SigpacEnclosureAdapter(fetcher(tmp_path, fake)).get_municipal_enclosures("2804")
    assert fake.calls == []

from pathlib import Path

import pytest

from parcel_intel.adapters.callejero_madrid.adapter import CallejeroMadridAdapter
from parcel_intel.adapters.callejero_madrid.client import SERVICE_FEED_URL
from parcel_intel.domain.provenance import Redistribution
from parcel_intel.ports.errors import StreetDirectorySourceUnavailableError
from tests.fixtures.callejero_madrid.servidor import (
    TODAY,
    ZIP_URL,
    FakeIdem,
    fetcher,
    refuse_network,
    resources,
)


def test_procedencia_interna_explicita_y_licencia_del_feed(tmp_path: Path) -> None:
    fake = FakeIdem(resources())
    snapshot = CallejeroMadridAdapter(fetcher(tmp_path, fake)).get_street_roads(["28043"])
    provenance = snapshot.provenance
    assert provenance.redistribution is Redistribution.INTERNAL_ONLY
    assert provenance.license == "CC BY 4.0 Comunidad de Madrid"
    assert provenance.url == ZIP_URL
    assert provenance.retrieved_at == TODAY
    assert snapshot.data_date == "2026-01-28T15:00:00Z"
    assert snapshot.deleted_records == 1
    assert {road.ine_code for road in snapshot.roads} == {"28043"}
    assert len(fake.calls) == 3


def test_sin_red_y_sin_cache_dice_que_falta_el_feed_de_servicio(tmp_path: Path) -> None:
    adapter = CallejeroMadridAdapter(fetcher(tmp_path, refuse_network, offline=True))
    with pytest.raises(StreetDirectorySourceUnavailableError) as error:
        adapter.get_street_roads(["28043"])
    assert error.value.resource == "feed de servicio"
    assert error.value.url == SERVICE_FEED_URL


def test_codigo_ine_mal_formado(tmp_path: Path) -> None:
    adapter = CallejeroMadridAdapter(fetcher(tmp_path, refuse_network))
    with pytest.raises(ValueError, match="5 dígitos"):
        adapter.get_street_roads(["043"])

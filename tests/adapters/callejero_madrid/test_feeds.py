import re

import pytest

from parcel_intel.adapters.callejero_madrid.feeds import (
    check_atom_feed,
    parse_dataset_feed,
    parse_service_entry,
)
from parcel_intel.ports.errors import StreetDirectoryFeedError
from tests.fixtures.callejero_madrid.servidor import (
    DATASET_FEED,
    DATASET_FEED_URL,
    SERVICE_FEED,
    ZIP_URL,
)


def test_entrada_real_con_espacio_final_en_el_codigo() -> None:
    assert b"IDEM_GDIE_G_CALLES </inspire_dls" in SERVICE_FEED
    assert parse_service_entry(SERVICE_FEED) == DATASET_FEED_URL


def test_feed_del_dataset_real() -> None:
    assert parse_dataset_feed(DATASET_FEED) == (
        ZIP_URL,
        "2026-01-28T15:00:00Z",
        "CC BY 4.0 Comunidad de Madrid",
    )


@pytest.mark.parametrize(
    "body",
    [b"<html>error</html>", b"no es xml", b'<feed xmlns="http://www.w3.org/2005/Atom"/>'],
)
def test_check_atom_feed_rechaza_lo_que_no_es_un_feed(body: bytes) -> None:
    with pytest.raises(StreetDirectoryFeedError):
        check_atom_feed(body)


def test_sin_updated_falla() -> None:
    head, entry = DATASET_FEED.split(b"<entry>", 1)
    body = head + b"<entry>" + re.sub(rb"<updated>[^<]*</updated>", b"", entry)
    with pytest.raises(StreetDirectoryFeedError, match="updated"):
        parse_dataset_feed(body)


def test_rights_con_espacios_de_borde_vale_pero_otro_texto_no() -> None:
    padded = DATASET_FEED.replace(
        b"<rights>CC BY 4.0 Comunidad de Madrid</rights>",
        b"<rights> CC BY 4.0 Comunidad de Madrid </rights>",
    )
    assert parse_dataset_feed(padded)[2] == "CC BY 4.0 Comunidad de Madrid"
    other = DATASET_FEED.replace(b"CC BY 4.0 Comunidad de Madrid</rights>", b"CC BY 4.0</rights>")
    with pytest.raises(StreetDirectoryFeedError, match="rights"):
        parse_dataset_feed(other)

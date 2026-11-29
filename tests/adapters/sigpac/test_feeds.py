import pytest

from parcel_intel.adapters.sigpac.feeds import (
    InvalidAtomFeedError,
    check_atom_feed,
    parse_dataset_feed,
    parse_service_entry,
)
from parcel_intel.ports.errors import SigpacMunicipalityNotListedError
from tests.fixtures.sigpac.servidor import FEED_28043, FEED_URL, SERVICE_FEED, ZIP_URL, dataset_feed


def test_feed_de_servicio_real_da_el_feed_del_municipio_y_el_nombre() -> None:
    assert parse_service_entry(SERVICE_FEED, "28043") == (
        FEED_URL.format("28043"),
        "COLMENAR DE OREJA",
    )
    assert parse_service_entry(SERVICE_FEED, "28013") == (FEED_URL.format("28013"), "ARANJUEZ")


def test_feed_del_municipio_real_da_el_zip_y_su_fecha() -> None:
    assert parse_dataset_feed(FEED_28043, "28043") == (
        ZIP_URL.format("28043"),
        "2025-12-15T15:00:00Z",
    )


def test_municipio_no_listado() -> None:
    with pytest.raises(SigpacMunicipalityNotListedError, match="no lista sigpac.28180"):
        parse_service_entry(SERVICE_FEED, "28180")


def test_codigo_del_titulo_distinto_del_pedido() -> None:
    body = SERVICE_FEED.replace(
        b"COLMENAR DE OREJA (28043)</title>", b"COLMENAR DE OREJA (28044)</title>"
    )
    with pytest.raises(SigpacMunicipalityNotListedError, match="otro código"):
        parse_service_entry(body, "28043")


def test_entrada_repetida_en_el_feed_de_servicio() -> None:
    body = SERVICE_FEED.replace(b"sigpac.28013<", b"sigpac.28043<")
    with pytest.raises(SigpacMunicipalityNotListedError, match="2 veces"):
        parse_service_entry(body, "28043")


@pytest.mark.parametrize("links", [(), (ZIP_URL.format("28043"), ZIP_URL.format("28043") + "x")])
def test_feed_del_municipio_sin_exactamente_un_shapefile(links: tuple[str, ...]) -> None:
    with pytest.raises(SigpacMunicipalityNotListedError, match="exactamente un enlace Shapefile"):
        parse_dataset_feed(dataset_feed("28043", links), "28043")


def test_enlace_fuera_de_la_idem() -> None:
    with pytest.raises(SigpacMunicipalityNotListedError, match="apunta fuera"):
        parse_dataset_feed(dataset_feed("28043", ("http://idem.comunidad.madrid/x.zip",)), "28043")


def test_entrada_del_zip_sin_updated() -> None:
    with pytest.raises(SigpacMunicipalityNotListedError, match="<updated>"):
        parse_dataset_feed(dataset_feed("28043", updated=""), "28043")


@pytest.mark.parametrize(
    "body",
    [
        b"<html><body>Error 500</body></html>",
        b"no es xml",
        b'<feed xmlns="http://www.w3.org/2005/Atom"><title>vacio</title></feed>',
    ],
)
def test_check_atom_feed_rechaza_lo_que_no_es_un_feed_con_entradas(body: bytes) -> None:
    with pytest.raises(InvalidAtomFeedError):
        check_atom_feed(body)

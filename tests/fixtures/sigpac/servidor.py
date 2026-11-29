"""Servidor falso de la IDEM para los tests de SIGPAC (historia #239): sirve las fixtures por
URL y registra cada llamada. Ningún test de SIGPAC llama a la red."""

from collections.abc import Mapping
from datetime import date
from pathlib import Path

from parcel_intel.adapters.raw_cache import CachedRawFetcher, HttpGet
from parcel_intel.adapters.sigpac.client import SERVICE_FEED_URL
from tests.fixtures.sigpac.generar_zip_sintetico import build_zip

DIRECTORY = Path(__file__).parent
SERVICE_FEED = (DIRECTORY / "feed_servicio_extracto.xml").read_bytes()
FEED_28043 = (DIRECTORY / "feed_municipio_28043.xml").read_bytes()
FEED_URL = (
    "https://idem.comunidad.madrid/recursos_cat_geo/Catalogo/atom/dataset_feeds/sigpac.tm.{}.xml"
)
ZIP_URL = "https://idem.comunidad.madrid/recursos_cat_geo/Catalogo/recursos/UsoDelSuelo/spacm_sigpac.tm.{}.zip"
TODAY = date(2026, 11, 29)


def dataset_feed(
    ine: str, links: tuple[str, ...] | None = None, updated: str = "2025-12-15T15:00:00Z"
) -> bytes:
    """Feed del municipio SINTÉTICO con los enlaces Shapefile dados (por defecto, el ZIP)."""
    hrefs = links if links is not None else (ZIP_URL.format(ine),)
    entries = "".join(
        f'<link rel="section" href="{href}" type="application/x-shapefile"/>' for href in hrefs
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<feed xmlns="http://www.w3.org/2005/Atom">'
        f"<title>Recintos SIGPAC sintéticos ({ine})</title>"
        f"<entry><title>Recintos SIGPAC ({ine})</title>"
        f"<updated>{updated}</updated>{entries}</entry>"
        "</feed>"
    ).encode()


def resources(zip_28043: bytes | None = None) -> dict[str, bytes]:
    """Lo que sirve la IDEM falsa: el extracto real del feed de servicio, el feed real de
    28043 y el ZIP sintético en la URL real del ZIP de 28043."""
    return {
        SERVICE_FEED_URL: SERVICE_FEED,
        FEED_URL.format("28043"): FEED_28043,
        ZIP_URL.format("28043"): zip_28043 if zip_28043 is not None else build_zip(),
    }


class FakeIdem:
    def __init__(self, served: Mapping[str, bytes]) -> None:
        self.served = dict(served)
        self.calls: list[str] = []

    def __call__(self, url: str, params: dict[str, str]) -> bytes:
        self.calls.append(url)
        assert params == {}, "SIGPAC se pide siempre sin parámetros"
        if url not in self.served:
            raise AssertionError(f"URL no servida en el test: {url}")
        return self.served[url]


def refuse_network(url: str, params: dict[str, str]) -> bytes:
    raise AssertionError(f"llamada de red no permitida: {url}")


def fetcher(cache: Path, http_get: HttpGet, offline: bool = False) -> CachedRawFetcher:
    return CachedRawFetcher(
        http_get,
        cache,
        lambda: TODAY,
        sleep=lambda _: None,
        offline=offline,
    )

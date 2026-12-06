"""IDEM falsa para los tests del Callejero (historia #624): sirve las fixtures por URL y
registra cada llamada. Ningún test del Callejero llama a la red (salvo el de integración)."""

from collections.abc import Mapping
from datetime import date
from pathlib import Path

from parcel_intel.adapters.callejero_madrid.client import SERVICE_FEED_URL
from parcel_intel.adapters.raw_cache import CachedRawFetcher, HttpGet
from tests.fixtures.callejero_madrid.generar_zip_sintetico import build_zip

DIRECTORY = Path(__file__).parent
SERVICE_FEED = (DIRECTORY / "feed_servicio_extracto.xml").read_bytes()
DATASET_FEED = (DIRECTORY / "callejero_cm_feed.xml").read_bytes()
DATASET_FEED_URL = (
    "https://idem.comunidad.madrid/recursos_cat_geo/Catalogo/atom/dataset_feeds/callejero/"
    "callejero.cm.xml"
)
ZIP_URL = (
    "https://idem.comunidad.madrid/recursos_cat_geo/Catalogo/recursos/Direcciones/Callejero_CM.zip"
)
TODAY = date(2026, 12, 5)


def resources(
    zip_bytes: bytes | None = None,
    service_feed: bytes = SERVICE_FEED,
    dataset_feed: bytes = DATASET_FEED,
) -> dict[str, bytes]:
    """Lo que sirve la IDEM falsa: el extracto real del feed de servicio, el feed real del
    dataset y el ZIP sintético en la URL real del ZIP."""
    return {
        SERVICE_FEED_URL: service_feed,
        DATASET_FEED_URL: dataset_feed,
        ZIP_URL: zip_bytes if zip_bytes is not None else build_zip(),
    }


class FakeIdem:
    def __init__(self, served: Mapping[str, bytes]) -> None:
        self.served = dict(served)
        self.calls: list[str] = []

    def __call__(self, url: str, params: dict[str, str]) -> bytes:
        self.calls.append(url)
        assert params == {}, "el Callejero se pide siempre sin parámetros"
        if url not in self.served:
            raise AssertionError(f"URL no servida en el test: {url}")
        return self.served[url]


def refuse_network(url: str, params: dict[str, str]) -> bytes:
    raise AssertionError(f"llamada de red no permitida: {url}")


def fetcher(cache: Path, http_get: HttpGet, offline: bool = False) -> CachedRawFetcher:
    return CachedRawFetcher(http_get, cache, lambda: TODAY, sleep=lambda _: None, offline=offline)

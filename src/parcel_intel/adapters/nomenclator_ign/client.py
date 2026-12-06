from typing import Protocol

import requests

NAMED_PLACE_URL = "https://api-features.ign.es/collections/namedplace/items"


class HttpGetter(Protocol):
    """Seam de red: una función `url, params -> bytes` (GET con querystring).

    Redefinido aquí en vez de importado de otro adapter: ningún adapter importa de otro."""

    def __call__(self, url: str, params: dict[str, str]) -> bytes: ...


def default_http_getter(url: str, params: dict[str, str]) -> bytes:
    response = requests.get(url, params=params, timeout=30)
    response.raise_for_status()
    return response.content

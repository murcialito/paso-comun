from typing import Protocol

import requests

SERVICE_FEED_URL = "https://idem.comunidad.madrid/recursos_cat_geo/Catalogo/atom/ds.cm_sigpac.xml"
"""Feed ATOM de servicio de los recintos SIGPAC de la Comunidad de Madrid (REGISTRY.md, #216)."""

ALLOWED_PREFIX = "https://idem.comunidad.madrid/"
"""Todo enlace que se sigue desde los feeds debe empezar así (CA4 de #239)."""


class HttpGetter(Protocol):
    """Seam de red: una función `url, params -> bytes` (mismo contrato que
    `adapters/public_utility_forests/client.py`, redefinido: ningún adapter importa de otro)."""

    def __call__(self, url: str, params: dict[str, str]) -> bytes: ...


def default_http_getter(url: str, params: dict[str, str]) -> bytes:
    response = requests.get(
        url, params=params, timeout=60, headers={"User-Agent": "parcel-intel-verificacion/0.1"}
    )
    response.raise_for_status()
    return response.content

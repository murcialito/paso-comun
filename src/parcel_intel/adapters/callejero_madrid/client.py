"""Cliente HTTP del Callejero de la Comunidad de Madrid (historia #624, ADR 0114)."""

from typing import Protocol

import requests

SERVICE_FEED_URL = (
    "https://idem.comunidad.madrid/recursos_cat_geo/Catalogo/atom/ds.cm_callejero.xml"
)
"""Feed ATOM de servicio del callejero de la Comunidad de Madrid (REGISTRY.md, #584)."""

ALLOWED_PREFIX = "https://idem.comunidad.madrid/"
"""Todo enlace que se sigue desde los feeds debe empezar así (CA1, CA10)."""

DATASET_CODE = "IDEM_GDIE_G_CALLES"
"""Código de la entrada del feed de servicio (en el feed real lleva un espacio final)."""


class HttpGetter(Protocol):
    """Seam de red: una función `url, params -> bytes` (mismo contrato que
    `adapters/sigpac/client.py`, redefinido: ningún adapter importa de otro)."""

    def __call__(self, url: str, params: dict[str, str]) -> bytes: ...


def default_http_getter(url: str, params: dict[str, str]) -> bytes:
    response = requests.get(
        url, params=params, timeout=300, headers={"User-Agent": "paso-comun-verificacion/0.1"}
    )
    response.raise_for_status()
    return response.content

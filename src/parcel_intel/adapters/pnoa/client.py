from typing import Protocol

import requests

WMS_ACTUAL_URL = "https://www.ign.es/wms-inspire/pnoa-ma"
WMS_HISTORICO_URL = "https://www.ign.es/wms/pnoa-historico"
USER_AGENT = "parcel-intel-verificacion/0.1"
"""User-Agent identificable del proyecto, el mismo que los demás clientes del IGN (lección
de #17: el de `requests` puede dar 5xx). Lo usan `imagenes-comparacion` e `imagenes-serie`
(historia #860)."""


class HttpGetter(Protocol):
    """Seam de red: una función `url, params -> bytes`.

    En producción es `requests.get`; en tests se sustituye por un doble que
    lee fixtures grabadas en `tests/fixtures/pnoa/`, para cumplir la regla
    de `CLAUDE.md` de que los tests no llaman a la red.
    """

    def __call__(self, url: str, params: dict[str, str]) -> bytes: ...


def default_http_getter(url: str, params: dict[str, str]) -> bytes:
    # El WMS pnoa-historico da 500 con gzip en algunas ventanas (#519): la imagen
    # ya va comprimida, así que pedimos la respuesta sin comprimir.
    headers = {"Accept-Encoding": "identity", "User-Agent": USER_AGENT}
    response = requests.get(url, params=params, headers=headers, timeout=30)
    response.raise_for_status()
    return response.content

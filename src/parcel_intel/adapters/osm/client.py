from typing import Protocol

import requests

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
USER_AGENT = "paso-comun/0.1"
"""Genérico, sin datos de contacto ni del usuario (ADR 0121)."""
REQUEST_TIMEOUT_S = 180


class HttpGetter(Protocol):
    """Seam de red: una función `url, params -> bytes` (GET con querystring)."""

    def __call__(self, url: str, params: dict[str, str]) -> bytes: ...


class OverpassHttpStatusError(Exception):
    """Respuesta HTTP que no es 2xx."""

    def __init__(self, status: int) -> None:
        super().__init__(f"HTTP {status}")
        self.status = status


def default_http_getter(url: str, params: dict[str, str]) -> bytes:
    response = requests.get(
        url, params=params, headers={"User-Agent": USER_AGENT}, timeout=REQUEST_TIMEOUT_S
    )
    if not response.ok:
        raise OverpassHttpStatusError(response.status_code)
    return response.content

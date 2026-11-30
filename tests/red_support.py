"""Clasificación de fallos de los tests `red` (historia #386).

Un servicio público que no responde (tiempo agotado, conexión rechazada, HTTP 5xx o 429) no es un
cambio de su respuesta: el test se reintenta y, si sigue sin responder, se omite. Cualquier otra
excepción (aserciones, errores de programación, respuestas que llegan pero no valen) es un fallo.
"""

import time
from collections.abc import Callable

import requests

SERVICE_UNAVAILABLE_PREFIX = "servicio no disponible"
MAX_RETRIES = 2
BACKOFF_SECONDS = (2.0, 5.0)

_RETRYABLE_STATUS = frozenset({429})
_MAX_CHAIN = 10


def _is_retryable_status(status: int) -> bool:
    return status in _RETRYABLE_STATUS or 500 <= status <= 599


def service_unavailable_cause(exc: BaseException) -> str | None:
    """Devuelve la causa legible si `exc` (o algo de su cadena `__cause__`/`__context__`,
    donde los adapters envuelven el error de red) es un servicio no disponible; si no, None.
    Una `AssertionError` nunca cuenta, aunque se haya lanzado dentro de un `except` de red."""
    seen: set[int] = set()
    current: BaseException | None = exc
    for _ in range(_MAX_CHAIN):
        if current is None or id(current) in seen:
            return None
        seen.add(id(current))
        if isinstance(current, AssertionError):
            return None
        if isinstance(current, requests.exceptions.Timeout):
            return f"tiempo agotado ({type(current).__name__})"
        if isinstance(current, requests.exceptions.ConnectionError):
            return f"error de conexión ({type(current).__name__})"
        if isinstance(current, requests.exceptions.HTTPError):
            response = current.response
            if response is not None and _is_retryable_status(response.status_code):
                return f"HTTP {response.status_code}"
        elif isinstance(current, (TimeoutError, ConnectionError)):
            return f"{type(current).__name__}"
        current = current.__cause__ or current.__context__
    return None


def run_with_service_retries(
    call: Callable[[], object],
    service: str,
    *,
    sleep: Callable[[float], None] = time.sleep,
    skip: Callable[[str], None],
) -> None:
    """Ejecuta `call`; si falla por servicio no disponible la repite hasta `MAX_RETRIES`
    veces con espera creciente y, agotadas, llama a `skip` con el motivo. Otras
    excepciones se propagan sin reintentar."""
    attempt = 0
    while True:
        try:
            call()
            return
        except BaseException as exc:
            cause = service_unavailable_cause(exc)
            if cause is None or not isinstance(exc, Exception):
                raise
            if attempt >= MAX_RETRIES:
                skip(f"{SERVICE_UNAVAILABLE_PREFIX}: {service}: {cause}")
                return
            sleep(BACKOFF_SECONDS[min(attempt, len(BACKOFF_SECONDS) - 1)])
            attempt += 1

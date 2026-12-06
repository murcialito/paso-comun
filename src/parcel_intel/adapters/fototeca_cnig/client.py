"""Cliente HTTP del WMS de la Fototeca Digital del CNIG (historia #626, ADR de #621)."""

import requests

WMS_URL = "https://wms-fototeca.idee.es/fototeca"
"""WMS de huellas (`GetFeatureInfo`) e imágenes (`GetMap` con `IMAGEN`). Es el que usa el visor
oficial; la dirección con `?` final de la ayuda del servicio es la misma."""

USER_AGENT = "paso-comun-verificacion/0.1"
TIMEOUT_S = 180
"""Un `GetMap` de 3.072 px tarda unos 6 s (REGISTRY.md, #626 CA2)."""


def default_http_getter(url: str, params: dict[str, str]) -> bytes:
    response = requests.get(
        url,
        params=params,
        headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"},
        timeout=TIMEOUT_S,
    )
    response.raise_for_status()
    return response.content

"""Historia #519: los clientes de imágenes del IGN piden la respuesta sin comprimir.

El WMS `pnoa-historico` da 500 si la petición lleva `Accept-Encoding: gzip, deflate`
(lo que envía `requests` por defecto) en algunas ventanas. Un JPEG o un PNG ya van
comprimidos, así que `identity` no cuesta nada. Los tests sustituyen `requests.get`
por un doble que captura la petición: no tocan la red.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest
import requests

from parcel_intel.adapters.evidence import pnoa_png
from parcel_intel.adapters.ign_historic import adapter as ign_historic
from parcel_intel.adapters.pnoa import client as pnoa_client

pytestmark = pytest.mark.acceptance

URL = "https://www.ign.es/wms/pnoa-historico"
PARAMS = {"service": "WMS", "request": "GetMap", "layers": "PNOA2009"}


class _FakeResponse:
    def __init__(self, status_code: int, content: bytes = b"\xff\xd8 jpeg") -> None:
        self.status_code = status_code
        self.content = content

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


class _Captura:
    """Doble de `requests.get`: guarda la última petición y responde lo indicado."""

    def __init__(self, status_code: int = 200) -> None:
        self.status_code = status_code
        self.llamadas: list[dict[str, Any]] = []

    def __call__(self, url: str, **kwargs: Any) -> _FakeResponse:
        self.llamadas.append({"url": url, **kwargs})
        return _FakeResponse(self.status_code)

    @property
    def cabeceras(self) -> Mapping[str, str]:
        return self.llamadas[-1].get("headers") or {}


def _captura(monkeypatch: pytest.MonkeyPatch, status_code: int = 200) -> _Captura:
    captura = _Captura(status_code)
    monkeypatch.setattr(requests, "get", captura)
    return captura


def _accept_encoding(cabeceras: Mapping[str, str]) -> list[str]:
    return [valor for clave, valor in cabeceras.items() if clave.lower() == "accept-encoding"]


def test_ca1_cliente_pnoa_pide_la_respuesta_sin_comprimir(monkeypatch: pytest.MonkeyPatch) -> None:
    """CA1. Dado el doble HTTP (sin red) cuando se llama a `pnoa.client.default_http_getter`
    entonces la petición lleva `Accept-Encoding: identity`."""
    captura = _captura(monkeypatch)

    pnoa_client.default_http_getter(URL, PARAMS)

    assert _accept_encoding(captura.cabeceras) == ["identity"]


def test_ca2_cliente_ign_historic_pide_identity_y_conserva_cabeceras(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA2. Dado el doble HTTP cuando se llama a `ign_historic.default_http_get` con unas
    cabeceras entonces la petición lleva `Accept-Encoding: identity` y conserva las
    cabeceras recibidas (`User-Agent`); si el llamador ya pasa su propio `Accept-Encoding`,
    se respeta el suyo."""
    captura = _captura(monkeypatch)

    ign_historic.default_http_get(URL, {"User-Agent": "parcel-intel-verificacion/0.1"})

    assert _accept_encoding(captura.cabeceras) == ["identity"]
    assert captura.cabeceras["User-Agent"] == "parcel-intel-verificacion/0.1"

    ign_historic.default_http_get(URL, {"Accept-Encoding": "gzip"})

    assert _accept_encoding(captura.cabeceras) == ["gzip"]


def test_ca3_cliente_png_pide_identity_y_conserva_user_agent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA3. Dado el doble HTTP cuando se llama a `evidence.default_png_http_get` entonces la
    petición lleva `Accept-Encoding: identity` y conserva el `User-Agent`."""
    captura = _captura(monkeypatch)

    pnoa_png.default_png_http_get(URL, PARAMS)

    assert _accept_encoding(captura.cabeceras) == ["identity"]
    assert captura.cabeceras["User-Agent"] == pnoa_png.USER_AGENT


@pytest.mark.parametrize(
    ("llamar", "error"),
    [
        (lambda: pnoa_client.default_http_getter(URL, PARAMS), requests.HTTPError),
        (
            lambda: ign_historic.default_http_get(URL, {}),
            ign_historic.HttpStatusError,
        ),
        (lambda: pnoa_png.default_png_http_get(URL, PARAMS), requests.HTTPError),
    ],
)
def test_ca4_un_error_http_sigue_levantando_la_excepcion_de_siempre(
    monkeypatch: pytest.MonkeyPatch,
    llamar: Any,
    error: type[Exception],
) -> None:
    """CA4. Dado un estado HTTP de error cuando se llama a cualquiera de los tres entonces el
    comportamiento de errores no cambia (`raise_for_status` / `HttpStatusError`)."""
    _captura(monkeypatch, status_code=500)

    with pytest.raises(error):
        llamar()


def test_ca5_registry_anota_el_500_con_gzip_y_la_politica_identity() -> None:
    """CA5. Dado el REGISTRY cuando se busca la fila del WMS `pnoa-historico` entonces anota
    que con `Accept-Encoding: gzip` el servidor puede dar 500 en ventanas concretas (caso
    Aranjuez, `PNOA2009`, 2026-12-02) y que los clientes de imágenes piden `identity`."""
    from pathlib import Path

    registry = Path(__file__).resolve().parents[2] / "src/parcel_intel/sources/REGISTRY.md"
    lineas = registry.read_text(encoding="utf-8").splitlines()
    fila = next(linea for linea in lineas if linea.startswith("| WMS histórico |"))

    assert "Accept-Encoding: gzip" in fila
    assert "500" in fila
    assert "Aranjuez" in fila
    assert "PNOA2009" in fila
    assert "2026-12-02" in fila
    assert "identity" in fila


@pytest.mark.integration
@pytest.mark.red
def test_ca6_con_red_pnoa2009_de_aranjuez_devuelve_jpeg() -> None:
    """CA6. [integración] Con red, la URL de `PNOA2009` de Aranjuez anterior devuelve 200
    `image/jpeg` con el cliente. (Se comprueba a mano en local; no bloquea la PR.)"""
    cuerpo = pnoa_client.default_http_getter(
        URL,
        {
            "service": "WMS",
            "version": "1.3.0",
            "request": "GetMap",
            "layers": "PNOA2009",
            "styles": "",
            "crs": "EPSG:25830",
            "bbox": "440167,4427767,440679,4428279",
            "width": "1024",
            "height": "1024",
            "format": "image/jpeg",
        },
    )
    assert cuerpo.startswith(b"\xff\xd8")

"""`default_http_get` del adaptador de imagen del IGN (historia #519): `identity` salvo que
el llamador fije su propio `Accept-Encoding`. No toca la red."""

from typing import Any

import pytest
import requests

from parcel_intel.adapters.ign_historic.adapter import USER_AGENT, default_http_get


class _Respuesta:
    def __init__(self, status_code: int = 200) -> None:
        self.status_code = status_code
        self.content = b"\xff\xd8"


@pytest.fixture
def llamadas(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    capturadas: list[dict[str, Any]] = []

    def fake_get(url: str, **kwargs: Any) -> _Respuesta:
        capturadas.append({"url": url, **kwargs})
        return _Respuesta()

    monkeypatch.setattr(requests, "get", fake_get)
    return capturadas


def test_sin_cabecera_del_llamador_pide_identity(llamadas: list[dict[str, Any]]) -> None:
    default_http_get("https://www.ign.es/wms/pnoa-historico", {"User-Agent": USER_AGENT})

    assert llamadas[0]["headers"] == {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}


def test_no_muta_el_mapa_de_cabeceras_del_llamador(llamadas: list[dict[str, Any]]) -> None:
    cabeceras = {"User-Agent": USER_AGENT}

    default_http_get("https://www.ign.es/wms/pnoa-historico", cabeceras)

    assert cabeceras == {"User-Agent": USER_AGENT}


def test_respeta_accept_encoding_del_llamador_en_cualquier_capitalizacion(
    llamadas: list[dict[str, Any]],
) -> None:
    default_http_get("https://www.ign.es/x", {"accept-encoding": "gzip"})

    assert llamadas[0]["headers"] == {"accept-encoding": "gzip"}

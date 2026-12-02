"""Cabeceras de `default_png_http_get` (historia #519): `identity` y el `User-Agent` de
siempre. No toca la red."""

from typing import Any

import pytest
import requests

from parcel_intel.adapters.evidence.pnoa_png import USER_AGENT, default_png_http_get


class _Respuesta:
    content = b"\x89PNG\r\n\x1a\n"

    def raise_for_status(self) -> None:
        return None


def test_pide_identity_y_conserva_user_agent(monkeypatch: pytest.MonkeyPatch) -> None:
    llamadas: list[dict[str, Any]] = []

    def fake_get(url: str, **kwargs: Any) -> _Respuesta:
        llamadas.append({"url": url, **kwargs})
        return _Respuesta()

    monkeypatch.setattr(requests, "get", fake_get)

    default_png_http_get("https://www.ign.es/wms-inspire/pnoa-ma", {"format": "image/png"})

    assert llamadas[0]["headers"] == {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}

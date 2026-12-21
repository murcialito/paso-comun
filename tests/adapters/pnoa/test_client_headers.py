"""Cabeceras del cliente WMS de PNOA (historia #519): `identity`, sin gzip."""

from typing import Any

import pytest
import requests

from parcel_intel.adapters.pnoa.client import default_http_getter


class _Respuesta:
    content = b"\xff\xd8 jpeg"

    def raise_for_status(self) -> None:
        return None


def test_default_http_getter_pide_identity_y_pasa_params(monkeypatch: pytest.MonkeyPatch) -> None:
    llamadas: list[dict[str, Any]] = []

    def fake_get(url: str, **kwargs: Any) -> _Respuesta:
        llamadas.append({"url": url, **kwargs})
        return _Respuesta()

    monkeypatch.setattr(requests, "get", fake_get)

    cuerpo = default_http_getter("https://www.ign.es/wms/pnoa-historico", {"layers": "PNOA2009"})

    assert cuerpo == b"\xff\xd8 jpeg"
    # Desde #860 también el User-Agent del proyecto (lección de #17).
    assert llamadas[0]["headers"] == {
        "Accept-Encoding": "identity",
        "User-Agent": "parcel-intel-verificacion/0.1",
    }
    assert llamadas[0]["params"] == {"layers": "PNOA2009"}

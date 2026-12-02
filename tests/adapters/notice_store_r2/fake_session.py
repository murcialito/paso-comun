"""Sesión HTTP falsa que graba las peticiones (sin red)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import requests

from parcel_intel.adapters.notice_store_r2 import R2Config, R2NoticeStore

ACCOUNT = "0123456789abcdef0123456789abcdef"
KEY_ID = "AKIATESTKEYID00000001"
SECRET = "secreto-de-prueba-muy-largo-0123456789"
NOW = datetime(2026, 12, 2, 10, 0, 0, tzinfo=UTC)


@dataclass
class Recorded:
    method: str
    url: str
    headers: dict[str, str]
    data: bytes | None
    timeout: float | None


def make_response(status: int, body: bytes = b"") -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response._content = body
    return response


class FakeSession(requests.Session):
    def __init__(self, responses: list[requests.Response | Exception]) -> None:
        super().__init__()
        self.responses = list(responses)
        self.calls: list[Recorded] = []

    def request(self, method: str, url: str, **kwargs: Any) -> requests.Response:  # type: ignore[override]
        self.calls.append(
            Recorded(
                method=method,
                url=url,
                headers=dict(kwargs.get("headers") or {}),
                data=kwargs.get("data"),
                timeout=kwargs.get("timeout"),
            )
        )
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class ObjectServerSession(requests.Session):
    """Servidor S3 mínimo en memoria detrás de la interfaz de sesión (para el contrato)."""

    def __init__(self) -> None:
        super().__init__()
        self.objects: dict[str, bytes] = {}

    def request(self, method: str, url: str, **kwargs: Any) -> requests.Response:  # type: ignore[override]
        parts = urlsplit(url)
        bucket, _, name = unquote(parts.path).lstrip("/").partition("/")
        key = f"{bucket}|{name}"
        headers = kwargs.get("headers") or {}
        if method == "GET" and name == "":
            prefix = parse_qs(parts.query).get("prefix", [""])[0]
            rows = "".join(
                f"<Contents><Key>{k.split('|', 1)[1]}</Key><Size>{len(v)}</Size></Contents>"
                for k, v in sorted(self.objects.items(), reverse=True)
                if k.startswith(f"{bucket}|{prefix}")
            )
            body = (
                '<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
                f"<IsTruncated>false</IsTruncated>{rows}</ListBucketResult>"
            )
            return make_response(200, body.encode())
        if method == "GET":
            if key not in self.objects:
                return make_response(404, b"<Error/>")
            return make_response(200, self.objects[key])
        if method == "PUT":
            if headers.get("If-None-Match") == "*" and key in self.objects:
                return make_response(412, b"<Error/>")
            self.objects[key] = kwargs.get("data") or b""
            return make_response(200)
        if method == "DELETE":
            self.objects.pop(key, None)
            return make_response(204)
        return make_response(500)


def make_config() -> R2Config:
    return R2Config(account_id=ACCOUNT, access_key_id=KEY_ID, secret_access_key=SECRET)


def make_store(
    responses: list[requests.Response | Exception], page_size: int | None = None
) -> tuple[R2NoticeStore, FakeSession]:
    session = FakeSession(responses)
    return R2NoticeStore(make_config(), session, lambda: NOW, page_size=page_size), session

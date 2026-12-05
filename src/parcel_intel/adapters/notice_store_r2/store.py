"""`R2NoticeStore`: el puerto `NoticeStore` sobre la API S3 de R2 (sin SDK, sin reintentos)."""

from __future__ import annotations

import hashlib
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import datetime
from urllib.parse import quote

import requests

from parcel_intel.adapters.notice_store_r2.config import R2Config
from parcel_intel.adapters.notice_store_r2.sigv4 import sign_request
from parcel_intel.ports.notice_store import (
    NoticeBucket,
    NoticeObjectExists,
    NoticeObjectMissing,
    NoticeStoreError,
    NoticeStoreUnavailable,
    StoredObject,
    validate_key,
    validate_prefix,
)

REGION = "auto"
SERVICE = "s3"
TIMEOUT_SECONDS = 60
_S3_NS = "{http://s3.amazonaws.com/doc/2006-03-01/}"
_MAX_PAGES = 10_000


class R2NoticeStore:
    def __init__(
        self,
        config: R2Config,
        session: requests.Session,
        clock: Callable[[], datetime],
        page_size: int | None = None,
    ) -> None:
        self._config = config
        self._session = session
        self._clock = clock
        self._page_size = page_size

    def __repr__(self) -> str:
        return "R2NoticeStore()"

    def _bucket_name(self, bucket: NoticeBucket) -> str:
        if bucket is NoticeBucket.PENDIENTES:
            return self._config.pending_bucket
        return self._config.published_bucket

    def _base(self, bucket: NoticeBucket) -> str:
        host = f"{self._config.account_id}.eu.r2.cloudflarestorage.com"
        return f"https://{host}/{self._bucket_name(bucket)}"

    def _send(
        self,
        operation: str,
        method: str,
        url: str,
        body: bytes = b"",
        extra: dict[str, str] | None = None,
    ) -> requests.Response:
        headers = dict(extra or {})
        payload_sha = hashlib.sha256(body).hexdigest()
        headers.update(
            sign_request(
                method,
                url,
                headers,
                payload_sha,
                access_key_id=self._config.access_key_id,
                secret_access_key=self._config.secret_access_key,
                region=REGION,
                service=SERVICE,
                now=self._clock(),
            )
        )
        try:
            response = self._session.request(
                method,
                url,
                headers=headers,
                data=body if body else None,
                timeout=TIMEOUT_SECONDS,
            )
        except requests.RequestException:
            raise NoticeStoreError(f"sin respuesta de R2 a {operation}") from None
        if response.status_code in (401, 403):
            raise NoticeStoreUnavailable(
                f"R2 rechazó las credenciales ({response.status_code}) en {operation}"
            )
        return response

    @staticmethod
    def _fail(operation: str, status: int) -> NoticeStoreError:
        return NoticeStoreError(f"R2 respondió {status} a {operation}")

    def list(self, bucket: NoticeBucket, prefix: str) -> tuple[StoredObject, ...]:
        validate_prefix(prefix)
        found: dict[str, StoredObject] = {}
        token: str | None = None
        for _ in range(_MAX_PAGES):
            params = [("list-type", "2")]
            if self._page_size is not None:
                params.append(("max-keys", str(self._page_size)))
            if prefix:
                params.append(("prefix", prefix))
            if token is not None:
                params.append(("continuation-token", token))
            query = "&".join(f"{quote(k, safe='')}={quote(v, safe='')}" for k, v in params)
            response = self._send("list", "GET", f"{self._base(bucket)}/?{query}")
            if response.status_code != 200:
                raise self._fail("list", response.status_code)
            try:
                root = ET.fromstring(response.content)
                for item in root.findall(f"{_S3_NS}Contents"):
                    key = item.findtext(f"{_S3_NS}Key")
                    size = item.findtext(f"{_S3_NS}Size")
                    if key is None or size is None:
                        raise ValueError
                    found[key] = StoredObject(key=key, size=int(size))
                truncated = (root.findtext(f"{_S3_NS}IsTruncated") or "").lower() == "true"
                token = root.findtext(f"{_S3_NS}NextContinuationToken")
            except (ET.ParseError, ValueError):
                raise NoticeStoreError("R2 devolvió una lista no válida en list") from None
            if not truncated:
                return tuple(found[k] for k in sorted(found))
            if not token:
                raise NoticeStoreError("R2 devolvió una lista no válida en list")
        raise NoticeStoreError("R2 devolvió demasiadas páginas en list")

    def read(self, bucket: NoticeBucket, key: str) -> bytes:
        validate_key(key)
        response = self._send("read", "GET", f"{self._base(bucket)}/{key}")
        if response.status_code == 404:
            raise NoticeObjectMissing("el objeto no existe")
        if response.status_code != 200:
            raise self._fail("read", response.status_code)
        return response.content

    def create(
        self,
        bucket: NoticeBucket,
        key: str,
        data: bytes,
        content_type: str,
        cache_control: str | None = None,
    ) -> None:
        validate_key(key)
        headers = {"Content-Type": content_type, "If-None-Match": "*"}
        if cache_control is not None:
            headers["Cache-Control"] = cache_control
        response = self._send("create", "PUT", f"{self._base(bucket)}/{key}", data, headers)
        if response.status_code == 412:
            raise NoticeObjectExists("ya existe un objeto con esa clave")
        if response.status_code not in (200, 201):
            raise self._fail("create", response.status_code)

    def delete(self, bucket: NoticeBucket, key: str) -> None:
        validate_key(key)
        response = self._send("delete", "DELETE", f"{self._base(bucket)}/{key}")
        if response.status_code not in (200, 202, 204, 404):
            raise self._fail("delete", response.status_code)

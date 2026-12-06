"""Ejemplos de firma SigV4 de AWS para S3 (ver ADR 0099 sobre cómo se obtuvieron)."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime

from parcel_intel.adapters.notice_store_r2.sigv4 import sign_request

ACCESS = "AKIAIOSFODNN7EXAMPLE"
SECRET = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
NOW = datetime(2013, 5, 24, 0, 0, 0, tzinfo=UTC)
EMPTY = hashlib.sha256(b"").hexdigest()


def _sign(method: str, url: str, headers: dict[str, str], payload: bytes) -> dict[str, str]:
    return sign_request(
        method,
        url,
        headers,
        hashlib.sha256(payload).hexdigest(),
        access_key_id=ACCESS,
        secret_access_key=SECRET,
        region="us-east-1",
        service="s3",
        now=NOW,
    )


def _signature(result: dict[str, str]) -> str:
    return result["Authorization"].rsplit("Signature=", 1)[1]


def test_get_object_con_range() -> None:
    out = _sign(
        "GET", "https://examplebucket.s3.amazonaws.com/test.txt", {"Range": "bytes=0-9"}, b""
    )
    assert out["Authorization"].startswith(
        "AWS4-HMAC-SHA256 Credential=AKIAIOSFODNN7EXAMPLE/20130524/us-east-1/s3/aws4_request,"
        " SignedHeaders=host;range;x-amz-content-sha256;x-amz-date, Signature="
    )
    assert _signature(out) == "f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41"


def test_put_object() -> None:
    out = _sign(
        "PUT",
        "https://examplebucket.s3.amazonaws.com/test$file.text",
        {
            "Date": "Fri, 24 May 2013 00:00:00 GMT",
            "x-amz-storage-class": "REDUCED_REDUNDANCY",
        },
        b"Welcome to Amazon S3.",
    )
    assert (
        "SignedHeaders=date;host;x-amz-content-sha256;x-amz-date;x-amz-storage-class"
        in (out["Authorization"])
    )
    assert _signature(out) == "98ad721746da40c64f1a55b78f14c238d841ea1380cd77a1b5971af0ece108bd"


def test_get_bucket_lifecycle() -> None:
    out = _sign("GET", "https://examplebucket.s3.amazonaws.com/?lifecycle", {}, b"")
    assert _signature(out) == "fea454ca298b7da1c68078a5d1bdbfbbe0d65c699e0f91ac7a200a0136783543"


def test_get_bucket_max_keys_y_prefix() -> None:
    out = _sign("GET", "https://examplebucket.s3.amazonaws.com/?max-keys=2&prefix=J", {}, b"")
    assert _signature(out) == "34b48302e7b5fa45bde8084f4b7868a86f0a534bc59db6670ed5711ef69dc6f7"

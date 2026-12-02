"""Firma AWS Signature Version 4 por cabecera, solo con la stdlib (ADR 0077 §12)."""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Mapping
from datetime import UTC, datetime
from urllib.parse import parse_qsl, quote, unquote, urlsplit

_CONDITIONAL = frozenset(
    {"date", "range", "if-none-match", "if-match", "content-type", "content-md5", "cache-control"}
)
_ALGORITHM = "AWS4-HMAC-SHA256"


def _hmac(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _canonical_query(query: str) -> str:
    pairs = parse_qsl(query, keep_blank_values=True)
    encoded = sorted((quote(k, safe="-_.~"), quote(v, safe="-_.~")) for k, v in pairs)
    return "&".join(f"{k}={v}" for k, v in encoded)


def sign_request(
    method: str,
    url: str,
    headers: Mapping[str, str],
    payload_sha256: str,
    *,
    access_key_id: str,
    secret_access_key: str,
    region: str,
    service: str,
    now: datetime,
) -> dict[str, str]:
    """Devuelve `x-amz-date`, `x-amz-content-sha256` y `Authorization` para añadir a la petición.

    Se firman `host`, las cabeceras `x-amz-*` y las condicionales presentes (`date`, `range`,
    `if-none-match`, `content-type`…). La ruta se codifica una sola vez (S3).
    """
    parts = urlsplit(url)
    host = parts.netloc
    stamp = now.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    day = stamp[:8]

    to_sign: dict[str, str] = {k.lower(): " ".join(v.split()) for k, v in headers.items()}
    to_sign = {k: v for k, v in to_sign.items() if k.startswith("x-amz-") or k in _CONDITIONAL}
    to_sign["host"] = host
    to_sign["x-amz-content-sha256"] = payload_sha256
    to_sign["x-amz-date"] = stamp

    names = sorted(to_sign)
    canonical_headers = "".join(f"{n}:{to_sign[n]}\n" for n in names)
    signed_headers = ";".join(names)
    path = quote(unquote(parts.path) or "/", safe="/-_.~")
    canonical_request = "\n".join(
        [
            method.upper(),
            path,
            _canonical_query(parts.query),
            canonical_headers,
            signed_headers,
            payload_sha256,
        ]
    )
    scope = f"{day}/{region}/{service}/aws4_request"
    string_to_sign = "\n".join(
        [
            _ALGORITHM,
            stamp,
            scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )
    k = _hmac(("AWS4" + secret_access_key).encode("utf-8"), day)
    k = _hmac(k, region)
    k = _hmac(k, service)
    k = _hmac(k, "aws4_request")
    signature = hmac.new(k, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    return {
        "x-amz-date": stamp,
        "x-amz-content-sha256": payload_sha256,
        "Authorization": (
            f"{_ALGORITHM} Credential={access_key_id}/{scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        ),
    }

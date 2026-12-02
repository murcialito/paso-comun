"""Configuración de R2 desde el entorno (solo nombres en los errores)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

ENV_ACCOUNT_ID = "PASO_COMUN_R2_ACCOUNT_ID"
ENV_ACCESS_KEY_ID = "PASO_COMUN_R2_ACCESS_KEY_ID"
ENV_SECRET_ACCESS_KEY = "PASO_COMUN_R2_SECRET_ACCESS_KEY"
ENV_BUCKET_PENDING = "PASO_COMUN_AVISOS_BUCKET_PENDIENTES"
ENV_BUCKET_PUBLISHED = "PASO_COMUN_AVISOS_BUCKET_PUBLICADAS"
ENV_PUBLIC_URL = "PASO_COMUN_AVISOS_URL_PUBLICA"

DEFAULT_PENDING_BUCKET = "paso-comun-avisos-pendientes"
DEFAULT_PUBLISHED_BUCKET = "paso-comun-avisos-publicadas"

_ACCOUNT_RE = re.compile(r"[0-9a-f]{32}")
_BUCKET_RE = re.compile(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]")
_URL_RE = re.compile(r"https://[^\s/?#]+(/[^\s?#]*)?")


class MissingR2Settings(Exception):
    """Faltan o no valen ajustes; solo lleva los nombres de las variables."""

    def __init__(self, names: tuple[str, ...]) -> None:
        self.names = names
        super().__init__("faltan o no valen: " + ", ".join(names))


@dataclass(frozen=True)
class R2Config:
    account_id: str
    access_key_id: str = field(repr=False)
    secret_access_key: str = field(repr=False)
    pending_bucket: str = DEFAULT_PENDING_BUCKET
    published_bucket: str = DEFAULT_PUBLISHED_BUCKET
    public_base_url: str | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> R2Config:
        bad: list[str] = []
        account = env.get(ENV_ACCOUNT_ID, "")
        if not _ACCOUNT_RE.fullmatch(account):
            bad.append(ENV_ACCOUNT_ID)
        key_id = env.get(ENV_ACCESS_KEY_ID, "")
        if not key_id.strip():
            bad.append(ENV_ACCESS_KEY_ID)
        secret = env.get(ENV_SECRET_ACCESS_KEY, "")
        if not secret.strip():
            bad.append(ENV_SECRET_ACCESS_KEY)
        pending = env.get(ENV_BUCKET_PENDING) or DEFAULT_PENDING_BUCKET
        if not _BUCKET_RE.fullmatch(pending):
            bad.append(ENV_BUCKET_PENDING)
        published = env.get(ENV_BUCKET_PUBLISHED) or DEFAULT_PUBLISHED_BUCKET
        if not _BUCKET_RE.fullmatch(published):
            bad.append(ENV_BUCKET_PUBLISHED)
        public_url = env.get(ENV_PUBLIC_URL) or None
        if public_url is not None and (
            not _URL_RE.fullmatch(public_url) or public_url.endswith("/")
        ):
            bad.append(ENV_PUBLIC_URL)
        if bad:
            raise MissingR2Settings(tuple(bad))
        return cls(
            account_id=account,
            access_key_id=key_id,
            secret_access_key=secret,
            pending_bucket=pending,
            published_bucket=published,
            public_base_url=public_url,
        )

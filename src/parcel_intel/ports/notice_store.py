"""Puerto del almacén de avisos (historia #426, ADR 0097).

Lee y escribe objetos en los dos buckets de avisos (pendientes y publicadas) sin
sobrescribir nada: no hay `replace`. Los mensajes de error nunca llevan credenciales,
firmas ni el cuerpo de una respuesta.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, Protocol


class NoticeBucket(StrEnum):
    PENDIENTES = "pendientes"
    PUBLICADAS = "publicadas"


@dataclass(frozen=True)
class StoredObject:
    key: str
    size: int


class NoticeStoreError(Exception):
    """Mensaje sin credenciales, firma ni cuerpo de la respuesta."""


class NoticeObjectMissing(NoticeStoreError):
    """El objeto no existe."""


class NoticeObjectExists(NoticeStoreError):
    """Ya existe un objeto con esa clave (nada se sobrescribe)."""


class NoticeStoreUnavailable(NoticeStoreError):
    """Credenciales que faltan o que R2 rechaza (401/403)."""


_KEY_RE: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9/_.-]{0,255}$")


def validate_key(key: str) -> str:
    """Devuelve la clave si es admitida; si no, `ValueError` sin repetir su valor."""
    if not _KEY_RE.fullmatch(key) or ".." in key:
        raise ValueError("clave de objeto no admitida")
    return key


def validate_prefix(prefix: str) -> str:
    """Un prefijo es vacío o una clave admitida (puede acabar en `/`)."""
    if prefix == "":
        return prefix
    if not _KEY_RE.fullmatch(prefix) or ".." in prefix:
        raise ValueError("prefijo de objeto no admitido")
    return prefix


class NoticeStore(Protocol):
    def list(self, bucket: NoticeBucket, prefix: str) -> tuple[StoredObject, ...]:
        """Todas las páginas de ListObjectsV2, ordenadas por clave."""
        ...

    def read(self, bucket: NoticeBucket, key: str) -> bytes:
        """`NoticeObjectMissing` si no existe."""
        ...

    def create(
        self,
        bucket: NoticeBucket,
        key: str,
        data: bytes,
        content_type: str,
        cache_control: str | None = None,
    ) -> None:
        """Solo si no existe; `NoticeObjectExists` si ya existe."""
        ...

    def delete(self, bucket: NoticeBucket, key: str) -> None:
        """Idempotente: borrar lo que no existe no es error."""
        ...

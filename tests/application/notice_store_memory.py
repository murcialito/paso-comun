"""Doble en memoria del puerto `NoticeStore` (nombre sin `test_`; lo reutilizan #370 y #373)."""

from __future__ import annotations

from parcel_intel.ports.notice_store import (
    NoticeBucket,
    NoticeObjectExists,
    NoticeObjectMissing,
    StoredObject,
    validate_key,
    validate_prefix,
)


class InMemoryNoticeStore:
    def __init__(self) -> None:
        self.objects: dict[tuple[NoticeBucket, str], bytes] = {}
        self.operations: list[tuple[str, NoticeBucket, str]] = []

    def list(self, bucket: NoticeBucket, prefix: str) -> tuple[StoredObject, ...]:
        validate_prefix(prefix)
        self.operations.append(("list", bucket, prefix))
        return tuple(
            StoredObject(key=k, size=len(v))
            for (b, k), v in sorted(self.objects.items(), key=lambda kv: kv[0][1])
            if b == bucket and k.startswith(prefix)
        )

    def read(self, bucket: NoticeBucket, key: str) -> bytes:
        validate_key(key)
        self.operations.append(("read", bucket, key))
        try:
            return self.objects[(bucket, key)]
        except KeyError:
            raise NoticeObjectMissing("el objeto no existe") from None

    def create(
        self,
        bucket: NoticeBucket,
        key: str,
        data: bytes,
        content_type: str,
        cache_control: str | None = None,
    ) -> None:
        validate_key(key)
        self.operations.append(("create", bucket, key))
        if (bucket, key) in self.objects:
            raise NoticeObjectExists("ya existe un objeto con esa clave")
        self.objects[(bucket, key)] = data

    def delete(self, bucket: NoticeBucket, key: str) -> None:
        validate_key(key)
        self.operations.append(("delete", bucket, key))
        self.objects.pop((bucket, key), None)

"""Contrato común del puerto `NoticeStore`: el doble en memoria y el adapter (sesión falsa)."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from parcel_intel.adapters.notice_store_r2 import R2NoticeStore
from parcel_intel.ports.notice_store import (
    NoticeBucket,
    NoticeObjectExists,
    NoticeObjectMissing,
    NoticeStore,
)
from tests.adapters.notice_store_r2.fake_session import NOW, ObjectServerSession, make_config
from tests.application.notice_store_memory import InMemoryNoticeStore


def _memory() -> NoticeStore:
    return InMemoryNoticeStore()


def _adapter() -> NoticeStore:
    return R2NoticeStore(make_config(), ObjectServerSession(), lambda: NOW)


@pytest.fixture(params=[_memory, _adapter], ids=["memoria", "r2"])
def store(request: pytest.FixtureRequest) -> NoticeStore:
    factory: Callable[[], NoticeStore] = request.param
    return factory()


def test_crear_dos_veces_es_objeto_existente(store: NoticeStore) -> None:
    store.create(NoticeBucket.PENDIENTES, "a/b.json", b"1", "application/json")
    with pytest.raises(NoticeObjectExists):
        store.create(NoticeBucket.PENDIENTES, "a/b.json", b"2", "application/json")
    assert store.read(NoticeBucket.PENDIENTES, "a/b.json") == b"1"


def test_borrar_es_idempotente(store: NoticeStore) -> None:
    store.create(NoticeBucket.PENDIENTES, "x", b"1", "text/plain")
    store.delete(NoticeBucket.PENDIENTES, "x")
    store.delete(NoticeBucket.PENDIENTES, "x")
    with pytest.raises(NoticeObjectMissing):
        store.read(NoticeBucket.PENDIENTES, "x")


def test_lista_por_prefijo_ordenada(store: NoticeStore) -> None:
    for key in ("p/c", "p/a", "q/z", "p/b"):
        store.create(NoticeBucket.PENDIENTES, key, key.encode(), "text/plain")
    assert [o.key for o in store.list(NoticeBucket.PENDIENTES, "p/")] == ["p/a", "p/b", "p/c"]
    assert [o.size for o in store.list(NoticeBucket.PENDIENTES, "p/")] == [3, 3, 3]
    assert store.list(NoticeBucket.PUBLICADAS, "p/") == ()


def test_claves_no_admitidas(store: NoticeStore) -> None:
    with pytest.raises(ValueError):
        store.read(NoticeBucket.PENDIENTES, "../x")

"""Prueba real contra los buckets de pruebas de R2 (la pasa a mano el fundador; runbook §10)."""

from __future__ import annotations

import os
from datetime import UTC, datetime

import pytest
import requests

from parcel_intel.adapters.notice_store_r2 import R2Config, R2NoticeStore
from parcel_intel.ports.notice_store import NoticeBucket, NoticeObjectExists, NoticeObjectMissing

pytestmark = [
    pytest.mark.integration,
    pytest.mark.fuera_de_ci,
    pytest.mark.skipif(
        os.environ.get("PASO_COMUN_AVISOS_R2_PRUEBAS") != "1",
        reason="solo con PASO_COMUN_AVISOS_R2_PRUEBAS=1 y las credenciales de R2 en el entorno",
    ),
]

PREFIX = "pruebas-370/"


def test_ciclo_completo_en_los_buckets_de_pruebas() -> None:
    env = {
        **os.environ,
        "PASO_COMUN_AVISOS_BUCKET_PENDIENTES": "paso-comun-avisos-pruebas",
        "PASO_COMUN_AVISOS_BUCKET_PUBLICADAS": "paso-comun-avisos-publicadas-pruebas",
    }
    config = R2Config.from_env(env)
    store = R2NoticeStore(
        config, requests.Session(), lambda: datetime.now(UTC), page_size=2
    )
    keys = [f"{PREFIX}{name}.txt" for name in ("a", "b", "c")]
    try:
        for key in keys:
            store.create(NoticeBucket.PENDIENTES, key, key.encode(), "text/plain")
        with pytest.raises(NoticeObjectExists):
            store.create(NoticeBucket.PENDIENTES, keys[0], b"otro", "text/plain")
        assert store.read(NoticeBucket.PENDIENTES, keys[1]) == keys[1].encode()
        listed = store.list(NoticeBucket.PENDIENTES, PREFIX)
        assert [o.key for o in listed] == keys  # 3 objetos con max-keys=2: dos páginas
        store.create(NoticeBucket.PUBLICADAS, keys[0], b"x", "text/plain")
    finally:
        for key in keys:
            store.delete(NoticeBucket.PENDIENTES, key)
            store.delete(NoticeBucket.PENDIENTES, key)
        store.delete(NoticeBucket.PUBLICADAS, keys[0])
    with pytest.raises(NoticeObjectMissing):
        store.read(NoticeBucket.PENDIENTES, keys[0])

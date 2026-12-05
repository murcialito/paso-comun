from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
import requests

from parcel_intel.adapters.notice_store_r2 import MissingR2Settings, R2Config
from parcel_intel.ports.notice_store import (
    NoticeBucket,
    NoticeObjectExists,
    NoticeObjectMissing,
    NoticeStoreError,
    NoticeStoreUnavailable,
)
from tests.adapters.notice_store_r2.fake_session import (
    ACCOUNT,
    KEY_ID,
    SECRET,
    make_config,
    make_response,
    make_store,
)

FIXTURES = Path(__file__).parents[2] / "fixtures" / "notice_store_r2"
BASE = f"https://{ACCOUNT}.eu.r2.cloudflarestorage.com/paso-comun-avisos-pendientes"


def test_lista_recorre_paginas_y_ordena() -> None:
    store, session = make_store(
        [
            make_response(200, (FIXTURES / "list_page1.xml").read_bytes()),
            make_response(200, (FIXTURES / "list_page2.xml").read_bytes()),
        ],
        page_size=2,
    )
    objects = store.list(NoticeBucket.PENDIENTES, "pendientes/")
    assert [o.key for o in objects] == [
        "pendientes/aaa/aviso.json",
        "pendientes/ccc/aviso.json",
        "pendientes/ddd/aviso.json",
    ]
    assert [o.size for o in objects] == [110, 120, 130]
    assert len(session.calls) == 2
    assert session.calls[0].url == f"{BASE}/?list-type=2&max-keys=2&prefix=pendientes%2F"
    assert "continuation-token=token%2Bde%2Fprueba%3D" in session.calls[1].url
    assert all(c.method == "GET" for c in session.calls)


def test_crear_firma_el_sha256_real_y_pide_no_sobrescribir() -> None:
    store, session = make_store([make_response(200)])
    store.create(NoticeBucket.PUBLICADAS, "fotos/a.jpg", b"datos", "image/jpeg", "no-cache")
    call = session.calls[0]
    assert call.method == "PUT"
    assert call.url == (
        f"https://{ACCOUNT}.eu.r2.cloudflarestorage.com/paso-comun-avisos-publicadas/fotos/a.jpg"
    )
    assert call.headers["If-None-Match"] == "*"
    assert call.headers["x-amz-content-sha256"] == hashlib.sha256(b"datos").hexdigest()
    assert call.headers["Content-Type"] == "image/jpeg"
    assert call.headers["Cache-Control"] == "no-cache"
    assert call.data == b"datos"
    assert call.timeout == 60
    auth = call.headers["Authorization"]
    assert "/20261202/auto/s3/aws4_request" in auth
    assert "if-none-match" in auth


def test_leer_y_borrar() -> None:
    store, session = make_store([make_response(200, b"hola"), make_response(204)])
    assert store.read(NoticeBucket.PENDIENTES, "decisiones/x.json") == b"hola"
    store.delete(NoticeBucket.PENDIENTES, "decisiones/x.json")
    assert [c.method for c in session.calls] == ["GET", "DELETE"]
    assert session.calls[0].url == f"{BASE}/decisiones/x.json"
    assert session.calls[0].headers["x-amz-content-sha256"] == hashlib.sha256(b"").hexdigest()


def test_errores_de_estado() -> None:
    store, _ = make_store(
        [make_response(404), make_response(412), make_response(401), make_response(500)]
    )
    with pytest.raises(NoticeObjectMissing):
        store.read(NoticeBucket.PENDIENTES, "a")
    with pytest.raises(NoticeObjectExists):
        store.create(NoticeBucket.PENDIENTES, "a", b"", "text/plain")
    with pytest.raises(NoticeStoreUnavailable):
        store.read(NoticeBucket.PENDIENTES, "a")
    with pytest.raises(NoticeStoreError) as error:
        store.read(NoticeBucket.PENDIENTES, "a")
    assert type(error.value) is NoticeStoreError


def test_403_es_no_disponible_y_borrar_inexistente_no_falla() -> None:
    store, _ = make_store([make_response(403), make_response(404)])
    with pytest.raises(NoticeStoreUnavailable):
        store.list(NoticeBucket.PENDIENTES, "")
    store.delete(NoticeBucket.PENDIENTES, "a")


def test_ningun_mensaje_ni_repr_filtra_secretos() -> None:
    body = b"<Error>cuerpo-secreto-de-la-respuesta</Error>"
    conn = requests.ConnectionError(f"fallo {SECRET} {KEY_ID}")
    store, session = make_store(
        [make_response(500, body), make_response(403, body), make_response(412, body), conn]
    )
    messages: list[str] = []
    for action in (
        lambda: store.read(NoticeBucket.PENDIENTES, "a"),
        lambda: store.read(NoticeBucket.PENDIENTES, "a"),
        lambda: store.create(NoticeBucket.PENDIENTES, "a", b"x", "text/plain"),
        lambda: store.read(NoticeBucket.PENDIENTES, "a"),
    ):
        with pytest.raises(NoticeStoreError) as error:
            action()
        messages.append(str(error.value) + repr(error.value) + repr(error.value.__cause__))
    assert error.value.__cause__ is None
    auth = session.calls[0].headers["Authorization"]
    forbidden = [SECRET, KEY_ID, auth, "Authorization", "cuerpo-secreto"]
    for text in [*messages, repr(store), repr(make_config())]:
        for value in forbidden:
            assert value not in text


@pytest.mark.parametrize(
    "key", ["a/../b", "a b", "a%20b", "a?b", "/abc", "", "a" * 257, "a\nb", "..", "a#b"]
)
def test_claves_no_admitidas_fallan_antes_de_la_url(key: str) -> None:
    store, session = make_store([])
    for operation in (
        lambda: store.read(NoticeBucket.PENDIENTES, key),
        lambda: store.create(NoticeBucket.PENDIENTES, key, b"", "text/plain"),
        lambda: store.delete(NoticeBucket.PENDIENTES, key),
    ):
        with pytest.raises(ValueError):
            operation()
    assert session.calls == []


@pytest.mark.parametrize("prefix", ["a b", "/x", "a/../b", "a?b"])
def test_prefijos_no_admitidos(prefix: str) -> None:
    store, session = make_store([])
    with pytest.raises(ValueError):
        store.list(NoticeBucket.PENDIENTES, prefix)
    assert session.calls == []


def test_lista_no_valida() -> None:
    store, _ = make_store([make_response(200, b"<no xml")])
    with pytest.raises(NoticeStoreError):
        store.list(NoticeBucket.PENDIENTES, "")


def _env(**over: str) -> dict[str, str]:
    env = {
        "PASO_COMUN_R2_ACCOUNT_ID": ACCOUNT,
        "PASO_COMUN_R2_ACCESS_KEY_ID": KEY_ID,
        "PASO_COMUN_R2_SECRET_ACCESS_KEY": SECRET,
    }
    env.update(over)
    return env


def test_config_por_defecto_y_repr() -> None:
    config = R2Config.from_env(_env())
    assert config.pending_bucket == "paso-comun-avisos-pendientes"
    assert config.published_bucket == "paso-comun-avisos-publicadas"
    assert config.public_base_url is None
    assert SECRET not in repr(config)
    assert KEY_ID not in repr(config)


@pytest.mark.parametrize(
    ("missing", "name"),
    [
        ("PASO_COMUN_R2_ACCOUNT_ID", "PASO_COMUN_R2_ACCOUNT_ID"),
        ("PASO_COMUN_R2_ACCESS_KEY_ID", "PASO_COMUN_R2_ACCESS_KEY_ID"),
        ("PASO_COMUN_R2_SECRET_ACCESS_KEY", "PASO_COMUN_R2_SECRET_ACCESS_KEY"),
    ],
)
def test_config_sin_variable(missing: str, name: str) -> None:
    env = _env()
    del env[missing]
    with pytest.raises(MissingR2Settings) as error:
        R2Config.from_env(env)
    assert error.value.names == (name,)
    assert SECRET not in str(error.value)


@pytest.mark.parametrize(
    ("var", "value"),
    [
        ("PASO_COMUN_R2_ACCOUNT_ID", "abc"),
        ("PASO_COMUN_R2_ACCOUNT_ID", "G" * 32),
        ("PASO_COMUN_AVISOS_URL_PUBLICA", "http://x.example"),
        ("PASO_COMUN_AVISOS_URL_PUBLICA", "https://x.example/"),
        ("PASO_COMUN_AVISOS_URL_PUBLICA", "https://x.example/a?b=1"),
    ],
)
def test_config_valores_no_validos(var: str, value: str) -> None:
    with pytest.raises(MissingR2Settings) as error:
        R2Config.from_env(_env(**{var: value}))
    assert error.value.names == (var,)
    assert value not in str(error.value)


def test_config_url_publica_valida() -> None:
    config = R2Config.from_env(_env(PASO_COMUN_AVISOS_URL_PUBLICA="https://fotos.example/avisos"))
    assert config.public_base_url == "https://fotos.example/avisos"

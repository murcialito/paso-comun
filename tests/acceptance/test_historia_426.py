# ruff: noqa: E501
"""Historia #426: almacén de avisos en R2 por la API S3 (port NoticeStore, SigV4 propia, doble en memoria).

Las docstrings copian el criterio literal y pasan de 100 columnas (de ahí el noqa).
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

from parcel_intel.adapters.notice_store_r2 import MissingR2Settings, R2Config, sign_request
from parcel_intel.ports.notice_store import (
    NoticeBucket,
    NoticeObjectExists,
    NoticeObjectMissing,
    NoticeStoreError,
    NoticeStoreUnavailable,
)
from tests.adapters.notice_store_r2 import test_contract, test_sigv4, test_store
from tests.adapters.notice_store_r2.fake_session import (
    ACCOUNT,
    KEY_ID,
    SECRET,
    make_config,
    make_response,
    make_store,
)
from tests.application.notice_store_memory import InMemoryNoticeStore

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).parents[2]


def test_ca1_firmas_sigv4_de_aws() -> None:
    """CA1. Dados los ejemplos de firma SigV4 publicados por AWS para S3 (GET Object con `Range`, PUT Object, GET Bucket Lifecycle y GET Bucket con `max-keys` y `prefix`), cuando se firman con `sign_request`, entonces las firmas coinciden con las de la página primaria."""
    test_sigv4.test_get_object_con_range()
    test_sigv4.test_put_object()
    test_sigv4.test_get_bucket_lifecycle()
    test_sigv4.test_get_bucket_max_keys_y_prefix()
    assert callable(sign_request)


def test_ca2_urls_region_sha256_y_paginas() -> None:
    """CA2. Dado `R2NoticeStore` con una sesión HTTP falsa que graba las peticiones, cuando se lista, lee, crea y borra, entonces las URLs son `https://<account_id>.eu.r2.cloudflarestorage.com/<bucket>/<clave>`, la región firmada es `auto`, `x-amz-content-sha256` es el sha256 real del cuerpo, `create` lleva `If-None-Match: *` y la lista recorre todas las páginas (`continuation-token`) y devuelve los objetos ordenados por clave (fixture con dos páginas)."""
    test_store.test_lista_recorre_paginas_y_ordena()
    test_store.test_crear_firma_el_sha256_real_y_pide_no_sobrescribir()
    test_store.test_leer_y_borrar()


def test_ca3_errores_sin_filtrar_secretos() -> None:
    """CA3. Dadas las respuestas 404 (leer), 412 (crear), 401/403 y 500, cuando ocurren, entonces se lanzan `NoticeObjectMissing`, `NoticeObjectExists`, `NoticeStoreUnavailable` y `NoticeStoreError`, y ningún mensaje ni `repr` contiene la clave secreta, el id de clave, la cabecera `Authorization` ni el cuerpo de la respuesta (test con valores conocidos). Borrar lo que no existe no es error."""
    store, _ = make_store(
        [
            make_response(404, SECRET.encode()),
            make_response(412, SECRET.encode()),
            make_response(403, SECRET.encode()),
            make_response(500, SECRET.encode()),
            make_response(404),
        ]
    )
    texts: list[str] = []
    for exc, call in (
        (NoticeObjectMissing, lambda: store.read(NoticeBucket.PENDIENTES, "a")),
        (NoticeObjectExists, lambda: store.create(NoticeBucket.PENDIENTES, "a", b"", "text/plain")),
        (NoticeStoreUnavailable, lambda: store.read(NoticeBucket.PENDIENTES, "a")),
        (NoticeStoreError, lambda: store.read(NoticeBucket.PENDIENTES, "a")),
    ):
        with pytest.raises(exc) as error:
            call()
        texts.append(str(error.value) + repr(error.value))
    store.delete(NoticeBucket.PENDIENTES, "a")
    for text in [*texts, repr(store), repr(make_config())]:
        assert SECRET not in text and KEY_ID not in text and "Authorization" not in text
    test_store.test_ningun_mensaje_ni_repr_filtra_secretos()


def test_ca4_configuracion_por_entorno() -> None:
    """CA4. Dado un entorno sin alguna de `PASO_COMUN_R2_ACCOUNT_ID`, `PASO_COMUN_R2_ACCESS_KEY_ID` o `PASO_COMUN_R2_SECRET_ACCESS_KEY` (o con un `account_id` que no son 32 hex, o una `PASO_COMUN_AVISOS_URL_PUBLICA` que no es `https://` sin `/` final), cuando se llama a `R2Config.from_env`, entonces lanza `MissingR2Settings` con solo los nombres; los buckets por defecto son `paso-comun-avisos-pendientes` y `paso-comun-avisos-publicadas`, y el `repr` de la configuración no muestra el secreto."""
    with pytest.raises(MissingR2Settings) as error:
        R2Config.from_env({})
    assert set(error.value.names) == {
        "PASO_COMUN_R2_ACCOUNT_ID",
        "PASO_COMUN_R2_ACCESS_KEY_ID",
        "PASO_COMUN_R2_SECRET_ACCESS_KEY",
    }
    test_store.test_config_por_defecto_y_repr()
    test_store.test_config_url_publica_valida()
    for var, value in (
        ("PASO_COMUN_R2_ACCOUNT_ID", "abc"),
        ("PASO_COMUN_AVISOS_URL_PUBLICA", "http://x.example"),
        ("PASO_COMUN_AVISOS_URL_PUBLICA", "https://x.example/"),
    ):
        test_store.test_config_valores_no_validos(var, value)
    assert ACCOUNT


@pytest.mark.parametrize(
    "key", ["a/../b", "a b", "a%20b", "a?b", "/abc"]
)
def test_ca5_claves_no_admitidas(key: str) -> None:
    """CA5. Dada una clave con `..`, espacios, `%`, `?` o que empieza por `/`, cuando se usa en cualquier operación, entonces `ValueError` antes de construir la URL."""
    test_store.test_claves_no_admitidas_fallan_antes_de_la_url(key)


def test_ca6_doble_en_memoria_cumple_el_contrato() -> None:
    """CA6. Dado `InMemoryNoticeStore` (`tests/application/notice_store_memory.py`), entonces cumple el mismo contrato que el adapter (un test parametrizado sobre los dos, el adapter con la sesión falsa): `create` dos veces = `NoticeObjectExists`, `delete` idempotente, `list` por prefijo ordenada."""
    store = InMemoryNoticeStore()
    test_contract.test_crear_dos_veces_es_objeto_existente(store)
    test_contract.test_borrar_es_idempotente(store)
    test_contract.test_lista_por_prefijo_ordenada(InMemoryNoticeStore())
    # El mismo contrato sobre el adapter lo ejecuta tests/adapters/notice_store_r2/test_contract.py.
    assert (ROOT / "tests/adapters/notice_store_r2/test_contract.py").is_file()


@pytest.mark.integration
@pytest.mark.fuera_de_ci
@pytest.mark.skipif(
    os.environ.get("PASO_COMUN_AVISOS_R2_PRUEBAS") != "1",
    reason="solo con PASO_COMUN_AVISOS_R2_PRUEBAS=1 y credenciales de R2",
)
def test_ca7_integracion_real_en_buckets_de_pruebas() -> None:
    """CA7. [integración, `integration` + `fuera_de_ci`, solo con `PASO_COMUN_AVISOS_R2_PRUEBAS=1`] Dados los buckets de pruebas `paso-comun-avisos-pruebas` y `paso-comun-avisos-publicadas-pruebas`, cuando se ejecuta el test bajo el prefijo `pruebas-370/`, entonces crea, lee, lista con `max-keys` pequeño (paginación real), recibe 412 en el segundo `create` y borra dos veces; el fundador lo pasa a mano y lo anota en `docs/runbook-avisos.md`."""
    from tests.adapters.notice_store_r2 import test_store_integration

    test_store_integration.test_ciclo_completo_en_los_buckets_de_pruebas()


def test_ca7_runbook_documenta_la_prueba() -> None:
    """CA7 (parte documental): el runbook tiene la sección nueva con el bucket público `eu` y el token limitado."""
    text = (ROOT / "docs/runbook-avisos.md").read_text(encoding="utf-8")
    assert "paso-comun-avisos-publicadas" in text
    assert "Object Read & Write" in text
    assert "PASO_COMUN_AVISOS_R2_PRUEBAS=1" in text


def test_ca8_requests_solo_en_adapters_y_sin_llm_ni_vision() -> None:
    """CA8. Dado `lint-imports`, entonces `requests` solo aparece en `adapters/` y los módulos nuevos no importan nada de LLM ni de visión."""
    result = subprocess.run(
        [sys.executable, "-m", "importlinter.cli", "--config", str(ROOT / "pyproject.toml")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout[-2000:]
    modules = [ROOT / "src/parcel_intel/ports/notice_store.py"]
    modules += sorted((ROOT / "src/parcel_intel/adapters/notice_store_r2").glob("*.py"))
    modules.append(ROOT / "tests/application/notice_store_memory.py")
    imported: set[str] = set()
    for path in modules:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                imported.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                imported.add(node.module.split(".")[0])
    assert not imported & {"PIL", "numpy", "openai", "anthropic", "boto3", "botocore", "cv2"}
    for path in (modules[0], modules[-1]):  # el port y el doble no importan requests
        assert "import requests" not in path.read_text(encoding="utf-8")

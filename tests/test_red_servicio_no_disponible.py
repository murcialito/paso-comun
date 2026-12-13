"""Clasificador y hook de los tests `red` (historia #386), sin red: excepciones simuladas."""

import pytest
import requests

from tests import red_support
from tests.red_support import (
    ServiceUnavailableExit,
    assert_exit_ok,
    run_with_service_retries,
    service_unavailable_cause,
)

pytest_plugins = ["pytester"]


def _http_error(status: int) -> requests.exceptions.HTTPError:
    response = requests.Response()
    response.status_code = status
    return requests.exceptions.HTTPError(f"{status}", response=response)


@pytest.mark.parametrize(
    "exc",
    [
        requests.exceptions.ReadTimeout("Read timed out"),
        requests.exceptions.ConnectTimeout("x"),
        requests.exceptions.ConnectionError("reset"),
        _http_error(500),
        _http_error(503),
        _http_error(429),
        TimeoutError("t"),
    ],
)
def test_servicio_no_disponible_se_clasifica(exc: BaseException) -> None:
    assert service_unavailable_cause(exc) is not None


def test_error_de_adapter_que_envuelve_un_timeout_cuenta() -> None:
    class AdapterError(Exception):
        pass

    cause: str | None = None
    try:
        try:
            raise requests.exceptions.ReadTimeout("api-features.idee.es Read timed out")
        except requests.exceptions.ReadTimeout as inner:
            raise AdapterError("no utilizable") from inner
    except AdapterError as exc:
        cause = service_unavailable_cause(exc)
    assert cause is not None and "tiempo agotado" in cause


@pytest.mark.parametrize(
    "exc",
    [
        AssertionError("bytes distintos"),
        KeyError("x"),
        ValueError("esquema"),
        _http_error(404),
        _http_error(400),
        RuntimeError("otro"),
    ],
)
def test_lo_que_no_es_de_servicio_no_se_clasifica(exc: BaseException) -> None:
    assert service_unavailable_cause(exc) is None


def test_aserto_dentro_de_un_except_de_red_no_es_caida() -> None:
    caught: AssertionError | None = None
    try:
        try:
            raise requests.exceptions.ConnectionError("x")
        except requests.exceptions.ConnectionError:
            raise AssertionError("la respuesta no vale") from None
    except AssertionError as exc:
        caught = exc
    assert caught is not None
    assert service_unavailable_cause(caught) is None


def test_reintenta_dos_veces_con_espera_creciente_y_omite() -> None:
    calls: list[int] = []
    waits: list[float] = []
    skipped: list[str] = []

    def call() -> None:
        calls.append(1)
        raise requests.exceptions.ReadTimeout("lento")

    run_with_service_retries(call, "idee", sleep=waits.append, skip=skipped.append)
    assert len(calls) == 3
    assert len(waits) == 2 and waits[0] < waits[1]
    assert skipped == ["servicio no disponible: idee: tiempo agotado (ReadTimeout)"]


def test_se_recupera_si_el_servicio_vuelve() -> None:
    calls: list[int] = []
    skipped: list[str] = []

    def call() -> None:
        calls.append(1)
        if len(calls) < 2:
            raise requests.exceptions.ConnectionError("x")

    run_with_service_retries(call, "ign", sleep=lambda _s: None, skip=skipped.append)
    assert len(calls) == 2 and skipped == []


def test_un_fallo_de_aserto_no_se_reintenta() -> None:
    calls: list[int] = []

    def call() -> None:
        calls.append(1)
        raise AssertionError("cambio real")

    with pytest.raises(AssertionError):
        run_with_service_retries(call, "ign", sleep=lambda _s: None, skip=lambda _m: None)
    assert len(calls) == 1


_CONFTEST = """
from tests.conftest import pytest_pyfunc_call  # noqa: F401
"""

_TESTS = """
import pytest
import requests

pytestmark = pytest.mark.red

def test_servicio_caido():
    raise requests.exceptions.ReadTimeout("Read timed out")

def test_cambio_real():
    assert 1 == 2

def test_error_de_programacion():
    {}["x"]

def test_bien():
    assert True

@pytest.mark.parametrize("n", [1])
def test_con_fixture_y_param(tmp_path, n):
    assert tmp_path.exists() and n == 1
"""


def test_hook_omite_falla_y_pasa_segun_el_caso(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(red_support, "BACKOFF_SECONDS", (0.0, 0.0))
    pytester.makeconftest(_CONFTEST)
    pytester.makepyfile(test_red=_TESTS)
    result = pytester.runpytest("-rs", "-p", "no:cacheprovider")
    result.assert_outcomes(passed=2, failed=2, skipped=1)
    result.stdout.fnmatch_lines(["*servicio no disponible: test_red.py: tiempo agotado*"])


def test_sin_marcador_red_no_se_omite(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(red_support, "BACKOFF_SECONDS", (0.0, 0.0))
    pytester.makeconftest(_CONFTEST)
    pytester.makepyfile(
        test_sin="""
import requests

def test_timeout_sin_marca():
    raise requests.exceptions.ReadTimeout("x")
"""
    )
    pytester.runpytest("-p", "no:cacheprovider").assert_outcomes(failed=1)


@pytest.mark.parametrize(
    "stderr",
    [
        "FALLO 28043 franja 1975: ReadTimeout",
        "FALLO 28043: ConnectTimeout: HTTPSConnectionPool timed out",
        "FALLO 28043: ConnectionError: Max retries exceeded",
        "FALLO 28043: HTTPError: HTTP 503 Service Unavailable",
        "FALLO 28043: HTTP 429",
        "linea ajena\nFALLO a franja 1975: ReadTimeout\nFALLO b franja 1991: ReadTimeout",
    ],
)
def test_salida_con_solo_servicio_no_disponible_lanza_excepcion_reconocida(stderr: str) -> None:
    with pytest.raises(ServiceUnavailableExit) as info:
        assert_exit_ok(1, stderr)
    assert service_unavailable_cause(info.value) is not None


@pytest.mark.parametrize(
    "stderr",
    [
        "FALLO 28043 franja 1975: ReadTimeout\nFALLO 28043: KeyError: 'x'",
        "FALLO 28043: HTTP 404",
        "",
        "error sin formato: ReadTimeout",
    ],
)
def test_salida_con_fallo_ajeno_o_vacia_es_aserto(stderr: str) -> None:
    with pytest.raises(AssertionError):
        assert_exit_ok(1, stderr)


def test_codigo_cero_no_hace_nada() -> None:
    assert_exit_ok(0, "FALLO 28043: ReadTimeout")

"""Historia #386: los tests `red` distinguen servicio caído o lento de un cambio real."""

from pathlib import Path

import pytest
import requests

from tests import red_support
from tests.red_support import run_with_service_retries, service_unavailable_cause

pytest_plugins = ["pytester"]
pytestmark = pytest.mark.acceptance

_ROOT = Path(__file__).resolve().parents[2]
_CONFTEST = "from tests.conftest import pytest_pyfunc_call  # noqa: F401\n"


def _run(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, body: str) -> pytest.RunResult:
    monkeypatch.setattr(red_support, "BACKOFF_SECONDS", (0.0, 0.0))
    pytester.makeconftest(_CONFTEST)
    pytester.makepyfile(
        test_red=f"import pytest\nimport requests\npytestmark = pytest.mark.red\n{body}"
    )
    return pytester.runpytest("-rs", "-p", "no:cacheprovider")


def test_ca1_servicio_que_no_responde_se_reintenta_y_se_omite(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dado un test marcado `red` cuyo servicio no responde (tiempo agotado, error de conexión,
    HTTP 5xx o 429), cuando se ejecuta, entonces el test se reintenta hasta 2 veces con espera
    creciente y, si sigue sin responder, queda omitido (skip) con el motivo «servicio no
    disponible: <servicio>: <causa>», no fallido."""
    waits: list[float] = []
    calls: list[int] = []

    def call() -> None:
        calls.append(1)
        raise requests.exceptions.ConnectionError("reset")

    skipped: list[str] = []
    run_with_service_retries(call, "ign", sleep=waits.append, skip=skipped.append)
    assert len(calls) == 3 and waits[0] < waits[1]
    assert skipped[0].startswith("servicio no disponible: ign: ")

    result = _run(
        pytester,
        monkeypatch,
        "def test_a():\n    raise requests.exceptions.ReadTimeout('Read timed out')\n",
    )
    result.assert_outcomes(skipped=1)
    result.stdout.fnmatch_lines(["*servicio no disponible: test_red.py: *"])


def test_ca2_el_servicio_responde_pero_la_asercion_falla(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dado un test `red` en el que el servicio responde pero la aserción falla (bytes, esquema,
    recuento…), cuando se ejecuta, entonces falla como hasta ahora y no se reintenta ni se
    omite."""
    result = _run(pytester, monkeypatch, "def test_a():\n    assert 1 == 2\n")
    result.assert_outcomes(failed=1)
    response = requests.Response()
    response.status_code = 404
    assert service_unavailable_cause(requests.HTTPError("404", response=response)) is None


def test_ca3_un_error_de_programacion_no_se_confunde_con_una_caida(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dado un fallo que no es de servicio (error de programación, p. ej. `AssertionError` o
    `KeyError` en el propio test), entonces no se confunde con caída: falla."""
    result = _run(pytester, monkeypatch, "def test_a():\n    {}['x']\n")
    result.assert_outcomes(failed=1)
    assert service_unavailable_cause(KeyError("x")) is None
    assert service_unavailable_cause(AssertionError("x")) is None


def test_ca4_el_resumen_separa_omitidos_de_fallos_y_solo_los_fallos_avisan() -> None:
    """Dado el resumen del job `red-externa`, cuando termina, entonces el aviso distingue «N
    omitidos por servicio no disponible» de «M fallos por cambio real», y solo los segundos
    emiten `::warning::`."""
    ci = (_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    job = ci.split("red-externa:", 1)[1]
    assert "omitidos por servicio no disponible" in job
    assert "fallos por cambio real" in job
    assert job.count("::warning::") == 1
    warning_line = next(line for line in job.splitlines() if "::warning::" in line)
    assert "fallos por cambio real" in warning_line
    assert "omitidos" not in warning_line


def test_ca5_el_clasificador_se_prueba_sin_red_con_excepciones_simuladas() -> None:
    """Dado el cambio, entonces el clasificador (qué excepciones cuentan como «servicio no
    disponible») se prueba sin red con excepciones simuladas, y `ruff`, `mypy`, `lint-imports` y
    `pytest` siguen en verde, con un test de aceptación por criterio."""
    unit = _ROOT / "tests" / "test_red_servicio_no_disponible.py"
    assert unit.is_file()
    assert "ReadTimeout" in unit.read_text(encoding="utf-8")
    assert service_unavailable_cause(requests.exceptions.ReadTimeout("x")) is not None

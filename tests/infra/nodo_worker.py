"""Lanza los tests del receptor de avisos (`infra/avisos-worker/test/*.test.mjs`) con `node --test`.

Historia #368 (ADR 0076), mismo patrón que `tests/site/nodo.py`: si `node` no está en el `PATH`,
el test **falla** con un mensaje claro; no se salta. Los tests de Node no usan la red: sustituyen
el `fetch` global por una función que lanza y usan dobles de R2 y de Turnstile.

Lección de #208: el contador de `node --test` cuenta el fichero como un test que pasa cuando el
patrón no casa con ninguno. Por eso aquí se cuentan los casos por nombre en la salida TAP y los
tests de Python exigen el número exacto de casos de cada criterio.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
WORKER = ROOT / "infra" / "avisos-worker"
TEST_DIR = WORKER / "test"

_OK_RE = re.compile(r"^\s*ok \d+ - (.+?)(?: # (SKIP|TODO).*)?$", re.MULTILINE)
_NOT_OK_RE = re.compile(r"^\s*not ok \d+ - (.+)$", re.MULTILINE)


@dataclass(frozen=True)
class NodeResult:
    returncode: int
    output: str
    passed: tuple[str, ...]
    failed: tuple[str, ...]


def worker_test_files() -> list[Path]:
    return sorted(TEST_DIR.glob("*.test.mjs"))


def run_worker_tests(pattern: str) -> NodeResult:
    """Ejecuta los casos cuyo nombre casa con `pattern` (regex de `--test-name-pattern`)."""
    node = shutil.which("node")
    assert node is not None, (
        "No se encuentra `node` en el PATH: los tests del receptor de avisos (historia #368) lo "
        "necesitan. En CI viene en la imagen ubuntu-latest; en local, instala Node >= 20."
    )
    ficheros = worker_test_files()
    assert ficheros, f"no hay tests de Node en {TEST_DIR}"
    proceso = subprocess.run(
        [
            node,
            "--test",
            "--test-reporter=tap",
            f"--test-name-pattern={pattern}",
            *(str(f) for f in ficheros),
        ],
        capture_output=True,
        text=True,
        cwd=WORKER,
        timeout=180,
        check=False,
    )
    salida = proceso.stdout + proceso.stderr
    nombre = re.compile(pattern)
    passed = tuple(
        m.group(1)
        for m in _OK_RE.finditer(salida)
        if m.group(2) is None and nombre.search(m.group(1))
    )
    failed = tuple(m.group(1) for m in _NOT_OK_RE.finditer(salida))
    return NodeResult(proceso.returncode, salida, passed, failed)


def assert_worker_tests_pass(pattern: str, exact: int) -> NodeResult:
    """Exige que casen exactamente `exact` casos, que pasen todos y que ninguno falle."""
    resultado = run_worker_tests(pattern)
    assert resultado.returncode == 0 and not resultado.failed, resultado.output
    assert len(resultado.passed) == exact, (
        f"{len(resultado.passed)} casos casan con {pattern!r} (se esperaban {exact}):\n"
        + "\n".join(resultado.passed)
    )
    return resultado


_VOLCADO = (
    'import { CONTRATO } from "./src/contrato.js";'
    'import * as plazos from "./src/plazos.js";'
    'import { TOPE_ENVIO } from "./src/manejador.js";'
    "console.log(JSON.stringify({ CONTRATO, ...plazos, TOPE_ENVIO }));"
)


def dump_constants() -> dict[str, Any]:
    """`CONTRATO`, las constantes de `plazos.js` y `TOPE_ENVIO` como JSON (patrón `volcar_base`
    de `tests/site/nodo.py`). #367 y #370 pueden usarlo para comparar su dominio con el contrato."""
    node = shutil.which("node")
    assert node is not None, "No se encuentra `node` en el PATH."
    proceso = subprocess.run(
        [node, "--input-type=module", "-e", _VOLCADO],
        capture_output=True,
        text=True,
        cwd=WORKER,
        timeout=60,
        check=False,
    )
    assert proceso.returncode == 0, proceso.stderr
    constantes: dict[str, Any] = json.loads(proceso.stdout)
    return constantes


def source_mentions(prefix: str) -> bool:
    """El prefijo de nombre (p. ej. `H368 CA2:`) aparece en algún `.test.mjs`."""
    return any(prefix in f.read_text(encoding="utf-8") for f in worker_test_files())

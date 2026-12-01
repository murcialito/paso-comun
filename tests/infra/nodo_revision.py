"""Lanza los tests del backoffice de revisión (`infra/revision-worker/test/*.test.mjs`) con
`node --test`.

Historia #417 (ADR 0078), con la forma de `tests/site/nodo.py` y de `tests/infra/nodo_worker.py`
(#368). Ese lanzador tiene su directorio fijo, así que no se reutiliza (diseño de #417, §6);
unificar los dos es una limpieza posterior. Si `node` no está en el `PATH`, el test **falla** con
un mensaje claro; no se salta. Los tests de Node no usan la red: sustituyen el `fetch` global por
una función que lanza y generan sus claves RSA y JWT sintéticos.

Lección de #208: el contador de `node --test` cuenta el fichero como un test que pasa cuando el
patrón no casa con ninguno. Por eso aquí se cuentan los casos por nombre en la salida TAP.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKER = ROOT / "infra" / "revision-worker"
TEST_DIR = WORKER / "test"

_OK_RE = re.compile(r"^\s*ok \d+ - (.+?)(?: # (SKIP|TODO).*)?$", re.MULTILINE)
_NOT_OK_RE = re.compile(r"^\s*not ok \d+ - (.+)$", re.MULTILINE)
_NOMBRE_RE = re.compile(r"""\btest\(\s*"(H(\d+) CA(\d+): [^"]+)\"""")


@dataclass(frozen=True)
class NodeResult:
    returncode: int
    output: str
    passed: tuple[str, ...]
    failed: tuple[str, ...]


def revision_test_files() -> list[Path]:
    return sorted(TEST_DIR.glob("*.test.mjs"))


def run_node_tests(pattern: str) -> NodeResult:
    """Ejecuta los casos cuyo nombre casa con `pattern` (regex de `--test-name-pattern`)."""
    node = shutil.which("node")
    assert node is not None, (
        "No se encuentra `node` en el PATH: los tests del backoffice de revisión (historia #417) "
        "lo necesitan. En CI viene en la imagen ubuntu-latest; en local, instala Node >= 20."
    )
    ficheros = revision_test_files()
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
        timeout=120,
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


def assert_node_tests_pass(pattern: str, minimum: int) -> NodeResult:
    """Exige al menos `minimum` casos que casen con `pattern`, que pasen todos y ninguno falle."""
    resultado = run_node_tests(pattern)
    assert resultado.returncode == 0 and not resultado.failed, resultado.output
    assert len(resultado.passed) >= minimum, (
        f"{len(resultado.passed)} casos casan con {pattern!r} (se esperaban al menos {minimum}):\n"
        + "\n".join(resultado.passed)
    )
    return resultado


def written_case_names(criterio: int, historia: int = 417) -> list[str]:
    """Nombres `H<historia> CA<n>: …` escritos en los `.test.mjs`, en orden de aparición
    (historia #394: la historia es un parámetro; por defecto, #417)."""
    nombres: list[str] = []
    for fichero in revision_test_files():
        for m in _NOMBRE_RE.finditer(fichero.read_text(encoding="utf-8")):
            if int(m.group(2)) == historia and int(m.group(3)) == criterio:
                nombres.append(m.group(1))
    return nombres


def run_node_script(script: Path, *args: str) -> str:
    """Ejecuta un módulo de Node (no un test) desde el directorio del Worker y devuelve su
    salida estándar; falla si sale con un código distinto de 0 (historia #394)."""
    node = shutil.which("node")
    assert node is not None, "No se encuentra `node` en el PATH (historia #394)."
    proceso = subprocess.run(
        [node, str(script), *args],
        capture_output=True,
        text=True,
        cwd=WORKER,
        timeout=120,
        check=False,
    )
    assert proceso.returncode == 0, proceso.stdout + proceso.stderr
    return proceso.stdout


def node_eval_json(codigo: str) -> object:
    """Evalúa `codigo` como módulo ES desde el directorio del Worker (los `import` son
    relativos a él) y devuelve el JSON que escribe en la salida estándar."""
    node = shutil.which("node")
    assert node is not None, "No se encuentra `node` en el PATH (historia #394)."
    proceso = subprocess.run(
        [node, "--input-type=module", "-e", codigo],
        capture_output=True,
        text=True,
        cwd=WORKER,
        timeout=60,
        check=False,
    )
    assert proceso.returncode == 0, proceso.stdout + proceso.stderr
    return json.loads(proceso.stdout)

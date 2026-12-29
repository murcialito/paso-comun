"""Reparte la suite en fragmentos equilibrados por duración (historia #1095).

`--fragmento i/N` deja solo los tests del fragmento `i`. El reparto es por fichero (así las fixtures
de módulo no se reconstruyen en varios fragmentos), pesado con `tests/duraciones.json` y
determinista: la misma selección y el mismo fichero dan el mismo reparto en cualquier máquina. Un
fichero sin duración registrada pesa según su número de tests: ninguno se pierde.

`--guardar-duraciones RUTA` escribe las duraciones por fichero de la ejecución.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

DURACIONES = Path(__file__).resolve().parent / "duraciones.json"
SEGUNDOS_POR_TEST_SIN_DATO = 0.5


def fichero_de(nodeid: str) -> str:
    return nodeid.split("::", 1)[0]


def repartir(
    tests_por_fichero: Mapping[str, int], duraciones: Mapping[str, float], total: int
) -> dict[str, int]:
    """Fichero -> fragmento (1..`total`): el más pesado primero, al fragmento menos cargado."""
    pesos = {
        f: duraciones[f] if f in duraciones else n * SEGUNDOS_POR_TEST_SIN_DATO
        for f, n in tests_por_fichero.items()
    }
    cargas = [0.0] * total
    reparto: dict[str, int] = {}
    for fichero in sorted(pesos, key=lambda f: (-pesos[f], f)):
        menor = min(range(total), key=lambda i: (cargas[i], i))
        cargas[menor] += pesos[fichero]
        reparto[fichero] = menor + 1
    return reparto


def leer_fragmento(valor: str) -> tuple[int, int]:
    indice, _, total = valor.partition("/")
    if not (indice.isdigit() and total.isdigit() and 1 <= int(indice) <= int(total)):
        raise pytest.UsageError(f"--fragmento espera i/N con 1 <= i <= N, no {valor!r}")
    return int(indice), int(total)


def leer_duraciones(ruta: Path = DURACIONES) -> dict[str, float]:
    if not ruta.exists():
        return {}
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    return {str(k): float(v) for k, v in datos.items()}


class _Cronometro:
    def __init__(self, ruta: Path) -> None:
        self.ruta = ruta
        self.segundos: Counter[str] = Counter()

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        # Con xdist los informes de los trabajadores llegan también al proceso principal.
        self.segundos[fichero_de(report.nodeid)] += report.duration  # type: ignore[assignment]

    def pytest_sessionfinish(self) -> None:
        datos = {f: round(s, 2) for f, s in sorted(self.segundos.items())}
        self.ruta.write_text(json.dumps(datos, indent=0) + "\n", encoding="utf-8")


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--fragmento", help="i/N: solo el fragmento i de N (historia #1095)")
    parser.addoption("--guardar-duraciones", help="fichero donde escribir las duraciones")


def pytest_configure(config: pytest.Config) -> None:
    ruta = config.getoption("--guardar-duraciones")
    if ruta and not hasattr(config, "workerinput"):
        config.pluginmanager.register(_Cronometro(Path(ruta)), "cronometro-de-fragmentos")


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Corre el último: reparte lo que queda tras `-m` y `-k`."""
    valor: str | None = config.getoption("--fragmento")
    if not valor:
        return
    indice, total = leer_fragmento(valor)
    reparto = repartir(Counter(fichero_de(i.nodeid) for i in items), leer_duraciones(), total)
    fuera: Sequence[pytest.Item] = [i for i in items if reparto[fichero_de(i.nodeid)] != indice]
    if fuera:
        config.hook.pytest_deselected(items=fuera)
        items[:] = [i for i in items if reparto[fichero_de(i.nodeid)] == indice]

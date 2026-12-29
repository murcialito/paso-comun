"""Historia #1095: `rapida` en 10 minutos o menos, repartida en fragmentos."""

import json
import os
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.fragmentos_support import fichero_de, leer_duraciones, repartir

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
CI = RAIZ / ".github" / "workflows" / "ci.yml"
COMPROBACIONES = ("preparar", "estaticas", "fragmentos", "serie-y-postgis")


def _jobs() -> dict[str, Any]:
    datos = yaml.safe_load(CI.read_text(encoding="utf-8"))
    jobs = datos["jobs"]
    assert isinstance(jobs, dict)
    return jobs


def _matriz() -> list[int]:
    matriz = _jobs()["fragmentos"]["strategy"]["matrix"]["fragmento"]
    assert isinstance(matriz, list)
    return matriz


def _recoger(*argumentos: str) -> list[str]:
    salida = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"]
        + list(argumentos),
        capture_output=True,
        text=True,
        cwd=RAIZ,
        check=False,
    )
    assert salida.returncode in (0, 5), salida.stdout[-2000:] + salida.stderr[-2000:]
    return [linea for linea in salida.stdout.splitlines() if "::" in linea]


def test_ca1_los_fragmentos_quedan_equilibrados_por_duracion() -> None:
    """Dada la PR de esta historia (es de riesgo porque toca el workflow), cuando corre CI en verde,
    entonces desde que arranca el primer job de `rapida` hasta que termina el job `rapida` pasan 10
    minutos o menos. La PR anota el tiempo, el run y la duración de cada fragmento
    (`gh run view <run> --json jobs`).

    El tiempo se mide en la PR; aquí, lo que lo sostiene: ningún fragmento carga mucho más que la
    media."""
    duraciones = leer_duraciones()
    existentes = {f: s for f, s in duraciones.items() if (RAIZ / f).is_file()}
    assert len(existentes) > 500
    total = len(_matriz())
    reparto = repartir(dict.fromkeys(existentes, 1), existentes, total)
    cargas = [sum(s for f, s in existentes.items() if reparto[f] == i) for i in _matriz()]
    assert max(cargas) <= 1.25 * sum(cargas) / total, cargas


def test_ca2_la_union_de_los_fragmentos_es_la_seleccion_de_antes_sin_repetidos() -> None:
    """Dada la suite que corre antes de fusionar, cuando se reparte en N fragmentos, entonces la
    unión de los fragmentos es exactamente la misma selección de antes (riesgo: suite completa; sin
    riesgo: unitarios y aceptaciones elegidas) y ningún test está en dos. Se comprueba con
    `--collect-only`. No se mueve, omite ni marca como lento ningún test para sacarlo de
    `rapida`."""
    seleccion = ["-m", "not integration and not serie", "tests/domain", "tests/infra"]
    antes = _recoger(*seleccion)
    total = len(_matriz())
    partes = [_recoger(*seleccion, "--fragmento", f"{i}/{total}") for i in _matriz()]
    assert Counter(t for parte in partes for t in parte) == Counter(antes)
    assert len(antes) > 1000

    # La suite completa, sin lanzar N recogidas: el mismo reparto sobre lo que se recoge entero.
    todo = _recoger("-m", "not integration and not serie")
    cuentas = Counter(fichero_de(t) for t in todo)
    reparto = repartir(cuentas, leer_duraciones(), total)
    assert set(reparto) == set(cuentas)
    assert set(reparto.values()) == set(_matriz())


def _paso_final(resultados: dict[str, str]) -> int:
    paso = _jobs()["rapida"]["steps"][-1]
    return subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", paso["run"]],
        env={
            "PATH": os.environ["PATH"],
            "RESULTADOS": json.dumps({k: {"result": v} for k, v in resultados.items()}),
        },
        capture_output=True,
        check=False,
    ).returncode


def test_ca3_rapida_es_un_job_final_que_falla_si_algo_no_acaba_en_verde() -> None:
    """Dado el workflow, cuando se lee, entonces hay un job final llamado `rapida` que depende
    (`needs`) de todos los jobs de comprobación, corre con `if: always()` y falla si alguno falla,
    se cancela o se omite sin deber. Un check obligatorio omitido cuenta como aprobado, y eso no
    puede pasar. El veto del fundador sigue bloqueando."""
    jobs = _jobs()
    final = jobs["rapida"]
    assert set(jobs) == {*COMPROBACIONES, "rapida", "completa", "red-externa"}
    assert set(final["needs"]) == set(COMPROBACIONES)
    assert final["if"] == "always()"
    veto = final["steps"][0]
    assert "'veto'" in veto["if"] and "exit 1" in veto["run"]
    for nombre in COMPROBACIONES:
        assert "continue-on-error" not in jobs[nombre], nombre
    assert shutil.which("jq")
    bien = dict.fromkeys(COMPROBACIONES, "success")
    assert _paso_final(bien) == 0
    for nombre in COMPROBACIONES:
        for resultado in ("failure", "cancelled", "skipped"):
            assert _paso_final({**bien, nombre: resultado}) != 0, (nombre, resultado)


def test_ca4_la_pr_sin_riesgo_usa_el_mismo_reparto_y_conserva_las_comprobaciones() -> None:
    """Dada una PR sin riesgo, cuando corre CI, entonces usa el mismo reparto (o menos fragmentos) y
    también termina en 10 minutos o menos. Se conservan ruff, mypy, lint-imports, los tests `serie`
    sin paralelo y las aceptaciones con PostGIS."""
    jobs = _jobs()
    assert _matriz() == list(range(1, len(_matriz()) + 1))
    assert jobs["fragmentos"]["env"]["FRAGMENTO"].endswith(f"/{len(_matriz())}")
    assert jobs["fragmentos"]["strategy"]["fail-fast"] is False
    for paso in jobs["fragmentos"]["steps"]:
        if "pytest" in paso.get("run", ""):
            assert '--fragmento "$FRAGMENTO"' in paso["run"], paso["name"]
    estaticas = json.dumps(jobs["estaticas"]["steps"])
    for orden in ("ruff check", "mypy", "lint-imports"):
        assert orden in estaticas
    serie = json.dumps(jobs["serie-y-postgis"])
    for orden in ("-p no:xdist", "migrate up", "acceptance and integration", "postgis/postgis"):
        assert orden in serie


def test_ca5_cada_fragmento_anota_los_tests_mas_lentos() -> None:
    """Dado cada fragmento, cuando termina, entonces su log incluye `--durations=25`. La PR anota
    los tests más lentos. Si un solo test o fichero impide cumplir CA1, se acelera sin quitarle
    aserciones (p. ej. fixture de módulo o sesión para no reconstruir lo mismo)."""
    pasos = [p for p in _jobs()["fragmentos"]["steps"] if "uv run pytest" in p.get("run", "")]
    assert len(pasos) == 3
    for paso in pasos:
        assert "--durations=25" in paso["run"], paso["name"]


def test_ca6_completa_sigue_pasando_toda_la_suite_y_gestionando_ci_roto() -> None:
    """Dado `completa`, cuando corre tras fusionar y cada noche, entonces sigue pasando toda la
    suite y abriendo o cerrando `ci-roto` como hasta ahora."""
    completa = _jobs()["completa"]
    pasos = json.dumps(completa["steps"])
    assert "--fragmento" not in pasos
    assert completa["if"] == "github.event_name != 'pull_request'"
    for esperado in (
        "not integration and not serie",
        "-p no:xdist",
        "acceptance and integration",
        "gh issue create",
        "gh issue close",
    ):
        assert esperado in pasos, esperado


def test_ca7_proceso_describe_los_fragmentos_el_job_final_y_como_reproducirlos() -> None:
    """`docs/proceso.md` (sección «CI») describe los fragmentos, el job final y cómo reproducir un
    fragmento en local."""
    proceso = (RAIZ / "docs" / "proceso.md").read_text(encoding="utf-8")
    seccion = proceso.split("\n## CI: ", 1)[1].split("\n## ", 1)[0]
    for esperado in ("--fragmento 3/8", "job final `rapida`", "if: always()", "duraciones.json"):
        assert esperado in seccion, esperado

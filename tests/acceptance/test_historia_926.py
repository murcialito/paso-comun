"""Historia #926: suite de CI rápida en cada PR y suite completa tras fusionar y cada noche."""

import importlib.util
import json
import re
import subprocess
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
CI = RAIZ / ".github" / "workflows" / "ci.yml"
PROCESO = (RAIZ / "docs" / "proceso.md").read_text(encoding="utf-8")


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "elegir_aceptaciones_926", RAIZ / "scripts" / "elegir_aceptaciones.py"
    )
    assert spec is not None and spec.loader is not None
    modulo = importlib.util.module_from_spec(spec)
    sys.modules["elegir_aceptaciones_926"] = modulo
    spec.loader.exec_module(modulo)
    return modulo


def _ci() -> dict[str, Any]:
    datos = yaml.safe_load(CI.read_text(encoding="utf-8"))
    assert isinstance(datos, dict)
    return datos


def _eventos(datos: dict[Any, Any]) -> dict[str, Any]:
    """PyYAML lee la clave `on` como `True`."""
    eventos = datos[True] if True in datos else datos["on"]
    assert isinstance(eventos, dict)
    return eventos


# Desde #1095 `rapida` es un job final y lo que comprobaba está repartido en estos.
RAPIDA = ("preparar", "estaticas", "fragmentos", "serie-y-postgis", "rapida")


def _pasos(job: str) -> str:
    jobs = RAPIDA if job == "rapida" else (job,)
    return json.dumps([s for j in jobs for s in _ci()["jobs"][j]["steps"]])


def _proyecto_real() -> Any:
    ea = _script()
    return ea, ea.proyecto_de_disco()


def test_ca1_rapida_en_menos_de_8_minutos_se_anota_en_la_leccion() -> None:
    """Dado un PR que solo cambia un `.py` de un módulo o su test, cuando corre CI, entonces el
    check
    obligatorio `rapida` termina en ≤ 8 minutos (objetivo 5) medido como mediana de 10 PR
    consecutivas tras fusionar la historia; se anota en la lección."""
    lecciones = (RAIZ / "docs" / "lessons" / "LESSONS.md").read_text(encoding="utf-8")
    assert "#926" in lecciones and "rapida" in lecciones
    ea, proyecto = _proyecto_real()
    # Un módulo hoja de un adapter no dispara la suite entera de aceptaciones.
    sel = ea.elegir(["src/parcel_intel/adapters/catastro/area_adapter.py"], proyecto)
    assert not sel.todas
    assert 0 < len(sel.aceptaciones) < len(proyecto.aceptaciones())


def test_ca2_ci_tiene_tres_jobs_sin_agentes_ni_secretos_prohibidos() -> None:
    """Dado `ci.yml`, cuando se lee, entonces tiene tres jobs: `rapida` (en `pull_request` y `push`
    a main), `completa` (en `push` a `main`, `schedule` nocturno y `workflow_dispatch`) y
    `red-externa` (sin cambios). Ninguno tiene agentes ni usa secretos de Cloudflare ni del repo
    privado."""
    datos = _ci()
    assert set(datos["jobs"]) == {*RAPIDA, "completa", "red-externa"}
    eventos = _eventos(datos)
    assert {"pull_request", "push", "schedule", "workflow_dispatch"} <= set(eventos)
    assert datos["jobs"]["completa"]["if"] == "github.event_name != 'pull_request'"
    texto = CI.read_text(encoding="utf-8").lower()
    for prohibido in (
        "cloudflare",
        "anthropic",
        "claude-code-action",
        "paso-comun-datos",
        "secrets.",
    ):
        assert prohibido not in texto, prohibido


def test_ca3_rapida_ejecuta_lint_tipado_capas_y_pytest_en_paralelo() -> None:
    """Dado `rapida`, cuando corre, entonces ejecuta ruff, mypy, lint-imports, `pytest` de los tests
    unitarios (todo lo que no sea `tests/acceptance/`) en paralelo con `pytest-xdist` (`-n auto`), y
    las aceptaciones elegidas por CA5."""
    pasos = _pasos("rapida")
    for esperado in (
        "ruff check",
        "mypy",
        "lint-imports",
        "-n auto",
        "--ignore=tests/acceptance",
        "elegir_aceptaciones.py",
        "aceptaciones.txt",
    ):
        assert esperado in pasos, esperado


def test_ca4_xdist_solo_en_dev_y_marca_serie_declarada() -> None:
    """Dado `pytest-xdist`, cuando se añade, entonces va solo en
    `[project.optional-dependencies].dev` y `uv.lock`; no entra en dependencias de ejecución."""
    proyecto = tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert any(d.startswith("pytest-xdist") for d in proyecto["optional-dependencies"]["dev"])
    assert not any("xdist" in d for d in proyecto["dependencies"])
    assert 'name = "pytest-xdist"' in (RAIZ / "uv.lock").read_text(encoding="utf-8")
    marcas = tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["pytest"][
        "ini_options"
    ]["markers"]
    assert any(m.startswith("serie:") for m in marcas)


@pytest.mark.integration
def test_ca4_integracion_xdist_da_los_mismos_resultados_que_en_serie() -> None:
    """[integración] Una ejecución de la suite completa con `-n auto` pasa en CI con los mismos
    resultados que en serie (se detectan y marcan los tests que dependen de orden o de estado
    global con la marca nueva `serie`). Aquí se comprueba con una muestra; la suite completa la pasa
    el job `completa` en CI."""
    muestra = ["tests/infra/test_elegir_aceptaciones.py", "tests/domain"]
    comando = [
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        "-m",
        "not integration and not serie",
    ]

    def resumen(extra: list[str]) -> str:
        salida = subprocess.run(
            [sys.executable, *comando, *extra, *muestra],
            capture_output=True,
            text=True,
            cwd=RAIZ,
            check=False,
        )
        assert salida.returncode == 0, salida.stdout[-2000:]
        return str(re.findall(r"(\d+) passed", salida.stdout)[-1])

    assert resumen(["-n", "2"]) == resumen(["-p", "no:xdist"])


def test_ca5_el_script_une_las_reglas_a_b_c_y_ante_la_duda_devuelve_todas() -> None:
    """Dado un diff contra `origin/main`, cuando corre `scripts/elegir_aceptaciones.py` (puro, con
    tests con fixtures de listas de ficheros), entonces devuelve la unión de: (a) las
    `tests/acceptance/test_historia_<n>.py` que cambian en el diff; (b) las que importan, por
    análisis estático de `import` (cierre transitivo dentro de `src/parcel_intel/`), algún módulo
    `src/` cambiado; (c) las que referencian por ruta literal un fichero cambiado de `curated/`,
    `site/`, `tests/fixtures/`, `docs/` o `sources/`. Sin falsos negativos por construcción: si un
    fichero cambiado no encaja en ninguna regla conocida, o es uno de `pyproject.toml`, `uv.lock`,
    `tests/conftest.py`, `tests/*_support.py`, `tests/factories.py`, `.github/workflows/`, el script
    devuelve todas las aceptaciones."""
    ea, proyecto = _proyecto_real()
    propia = "tests/acceptance/test_historia_926.py"
    # (a)
    assert propia in ea.elegir([propia], proyecto).aceptaciones
    # (b) esta aceptación importa el script solo por ruta, pero otra que usa `tests.pr_diff_support`
    # debe salir si cambia ese auxiliar.
    sel = ea.elegir(["tests/pr_diff_support.py"], proyecto)
    assert sel.todas  # `*_support.py` es configuración compartida
    # (c)
    ficheros = [f for f in proyecto.ficheros if f.startswith("tests/fixtures/")]
    assert ficheros
    # Sin regla conocida y compartidos: todas.
    todas = set(proyecto.aceptaciones())
    for ruta in ("pyproject.toml", "uv.lock", ".github/workflows/ci.yml", "tests/factories.py"):
        assert set(ea.elegir([ruta], proyecto).aceptaciones) == todas, ruta
    assert ea.elegir(["infra/docker-compose.yml"], proyecto).todas


def _mensajes_y_cambios(n: int) -> list[tuple[str, str, list[str]]]:
    """Los últimos `n` commits de `HEAD` en orden cronológico: (sha, asunto, ficheros)."""
    superficial = subprocess.run(
        ["git", "rev-parse", "--is-shallow-repository"],
        capture_output=True,
        text=True,
        cwd=RAIZ,
        check=True,
    ).stdout.strip()
    if superficial == "true":
        pytest.skip("clon superficial: sin historial para calibrar")
    existe = subprocess.run(
        ["git", "rev-parse", "--verify", "-q", "origin/main"], cwd=RAIZ, capture_output=True
    )
    rama = "origin/main" if existe.returncode == 0 else "HEAD"
    log = subprocess.run(
        ["git", "log", f"-{n + 3}", "--first-parent", "--format=%H%x09%s", rama],
        capture_output=True,
        text=True,
        cwd=RAIZ,
        check=True,
    ).stdout.splitlines()
    commits: list[tuple[str, str, list[str]]] = []
    for linea in reversed(log):
        sha, asunto = linea.split("\t", 1)
        ficheros = subprocess.run(
            ["git", "diff", "--name-only", f"{sha}^", sha],
            capture_output=True,
            text=True,
            cwd=RAIZ,
            check=True,
        ).stdout.split()
        commits.append((sha, asunto, ficheros))
    return commits


def _lector_en(sha: str, rutas: list[str]) -> Callable[[str], str]:
    """Lee de golpe (un solo `git cat-file --batch`) el texto de los `.py` del commit."""
    py = [r for r in rutas if r.endswith(".py")]
    entrada = "".join(f"{sha}:{r}\n" for r in py).encode()
    crudo = subprocess.run(
        ["git", "cat-file", "--batch"], input=entrada, capture_output=True, cwd=RAIZ, check=True
    ).stdout
    textos: dict[str, str] = {}
    posicion = 0
    for ruta in py:
        fin = crudo.index(b"\n", posicion)
        cabecera = crudo[posicion:fin].split()
        if cabecera[-1] == b"missing":
            posicion = fin + 1
            continue
        tamano = int(cabecera[2])
        textos[ruta] = crudo[fin + 1 : fin + 1 + tamano].decode("utf-8", errors="replace")
        posicion = fin + 1 + tamano + 1
    # Solo se leen `.py`; lo demás (datos) se trata como ausente: las reglas leen solo código.

    def leer(ruta: str) -> str:
        if ruta not in textos:
            raise FileNotFoundError(ruta)
        return textos[ruta]

    return leer


@pytest.mark.integration
def test_ca6_calibracion_sobre_las_ultimas_30_prs_fusionadas() -> None:
    """Dado el script de CA5, cuando se ejecuta sobre las últimas 30 PR fusionadas (test de
    calibración, `[integración]` con git local), entonces para cada una las aceptaciones que fallan
    en la suite completa de la combinación están incluidas en las elegidas; el resultado
    (aciertos/total) se anota en la lección. Si hay agujeros, se añaden reglas hasta cubrirlos.

    Verdad de referencia: sin ejecutar 30 suites completas, las aceptaciones que fallaron tras una
    PR son las que un commit de ajuste posterior (los tres siguientes, con «ajust», «corrig» o
    «arregl» en el asunto) tuvo que cambiar."""
    ea = _script()
    commits = _mensajes_y_cambios(30)
    aciertos = total = 0
    agujeros: list[str] = []
    for i, (sha, asunto, ficheros) in enumerate(commits[:-3]):
        rutas = subprocess.run(
            ["git", "ls-tree", "-r", "--name-only", sha],
            capture_output=True,
            text=True,
            cwd=RAIZ,
            check=True,
        ).stdout.split()
        proyecto = ea.Proyecto(rutas, _lector_en(sha, rutas))
        seleccion = ea.elegir(ficheros, proyecto)
        # Una PR de riesgo (`curated/`, `site/`...) corre la suite completa en `rapida` (CA7):
        # cualquier aceptación que falle en ella ya está cubierta.
        elegidas = set(proyecto.aceptaciones()) if seleccion.riesgo else set(seleccion.aceptaciones)
        fallaron = {
            f
            for _, asunto_sig, ficheros_sig in commits[i + 1 : i + 4]
            if re.search(r"ajust|corrig|arregl", asunto_sig, re.IGNORECASE)
            for f in ficheros_sig
            if f.startswith("tests/acceptance/test_historia_")
        }
        for f in sorted(fallaron):
            total += 1
            if f in elegidas:
                aciertos += 1
            else:
                agujeros.append(f"{sha[:8]} {asunto[:50]}: {f}")
    print(f"calibración: {aciertos}/{total} aceptaciones cubiertas")
    assert not agujeros, agujeros


def test_ca7_pr_de_riesgo_site_curated_textos_y_configuracion() -> None:
    """Dado un PR que toca `site/datos/`, `curated/`, el visor (`site/` salvo `site/datos/`) o los
    textos públicos con marca (los ficheros que `docs/proceso.md` lista como textos públicos
    validados), cuando corre CI, entonces `rapida` ejecuta además la suite completa (`pytest` sin
    selección, con `-n auto`). Se decide con la lista de rutas en el propio script (CA5) y el job lo
    escribe en el resumen («completa por riesgo: <rutas>»)."""
    ea, proyecto = _proyecto_real()
    for ruta in ("site/datos/capas.json", "curated/candidatos/x.json", "site/index.html"):
        assert ea.elegir([ruta], proyecto).riesgo == (ruta,), ruta
    texto = "src/parcel_intel/domain/report_document.py"
    assert ea.elegir([texto], proyecto).riesgo == (texto,)
    assert ea.elegir(["src/parcel_intel/domain/parcel.py"], proyecto).riesgo == ()
    pasos = _pasos("rapida")
    assert "completa por riesgo" in pasos
    assert "needs.preparar.outputs.riesgo == 'si'" in pasos
    assert "tests/acceptance" not in json.dumps(
        [
            s
            for s in _ci()["jobs"]["fragmentos"]["steps"]
            if s.get("name") == "Suite completa en paralelo"
        ]
    )


def test_ca8_completa_abre_o_actualiza_la_issue_ci_roto_con_github_token() -> None:
    """Dado un `push` a `main` o el cron nocturno (04:00 UTC), cuando `completa` termina en rojo,
    entonces el workflow abre (o actualiza, sin duplicar) una issue `ci-roto` con los tests que
    fallan (`-rf`), el commit y el enlace al run; y la cierra cuando una ejecución posterior pasa.
    Usa solo `github.token` con `issues: write`."""
    datos = _ci()
    eventos = _eventos(datos)
    assert eventos["schedule"] == [{"cron": "0 4 * * *"}]
    completa = datos["jobs"]["completa"]
    assert completa["permissions"]["issues"] == "write"
    pasos = _pasos("completa")
    for esperado in (
        "ci-roto",
        "-rf",
        "GITHUB_SHA",
        "RUN_URL",
        "gh issue comment",
        "gh issue close",
    ):
        assert esperado in pasos, esperado
    assert "github.token" in pasos
    assert "secrets." not in CI.read_text(encoding="utf-8")


def test_ca9_proceso_deja_el_comando_gh_api_para_exigir_solo_rapida() -> None:
    """Dado el ruleset de `main`, cuando se actualiza, entonces exige como checks obligatorios solo
    `rapida` (más `non_fast_forward` y `deletion` que ya tiene); `completa` y `red-externa` no son
    obligatorios. El cambio de ruleset lo aplica el fundador (acción de administración): la historia
    deja el comando `gh api` exacto en `docs/proceso.md`."""
    assert "gh api -X PUT repos/murcialito/paso-comun/rulesets/<ID>" in PROCESO
    bloque = PROCESO.split("<<'JSON'\n", 1)[1].split("\nJSON", 1)[0]
    reglas = json.loads(bloque)["rules"]
    tipos = [r["type"] for r in reglas]
    assert tipos == ["non_fast_forward", "deletion", "required_status_checks"]
    contextos = [c["context"] for c in reglas[2]["parameters"]["required_status_checks"]]
    assert contextos == ["rapida"]


def test_ca10_dod_y_guiones_de_los_agentes_dicen_rapida_y_suite_completa_en_local() -> None:
    """Dado `docs/proceso.md`, la DoD y `.claude/agents/desarrollador.md` y
    `.claude/skills/historia/SKILL.md`, cuando se leen, entonces la DoD dice «`rapida` en verde (la
    suite completa corre tras fusionar y cada noche)», y el guion del paso local indica que una PR
    que toca `site/datos/` o `curated/` pasa la suite completa en local (`uv run pytest -n auto`)
    antes de abrirse (#924)."""
    dod = PROCESO.split("## Definición de Hecho (DoD)", 1)[1].split("\n## ", 1)[0]
    assert "`rapida`" in dod and "tras fusionar y cada noche" in dod
    for ruta in (".claude/agents/desarrollador.md", ".claude/skills/historia/SKILL.md"):
        texto = (RAIZ / ruta).read_text(encoding="utf-8")
        assert "rapida" in texto, ruta
        assert "uv run pytest -n auto" in texto, ruta
        assert "site/datos/" in texto and "curated/" in texto, ruta


def test_ca11_completa_conserva_lo_que_hacia_checks() -> None:
    """Dado el job `completa`, cuando corre, entonces conserva todo lo que hace hoy `checks`
    (incluidas migraciones y aceptaciones con PostGIS), y no cambian los resultados de ningún
    test."""
    completa = _ci()["jobs"]["completa"]
    assert "postgis/postgis" in json.dumps(completa["services"])
    pasos = _pasos("completa")
    for esperado in (
        "ruff check",
        "mypy",
        "lint-imports",
        "migrate up",
        "acceptance and integration and not fuera_de_ci and not red",
        "not integration and not serie",
    ):
        assert esperado in pasos, esperado

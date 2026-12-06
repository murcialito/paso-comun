# ruff: noqa: E501
"""Apoyo de los tests del rescate de ramas (historia #517): clon con remoto bare temporal y `gh` simulado."""

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
SCRIPT = RAIZ / ".github" / "scripts" / "rescatar_rama.sh"
TOKEN = "ghs_TOKEN_SECRETO_123"

GH_FALSO = """#!/usr/bin/env bash
echo "$@" >> "$GH_LOG"
case "$1 $2" in
  "pr list") [ -n "${GH_PR_EXISTE:-}" ] && echo "${GH_PR_EXISTE}"; exit 0 ;;
esac
exit 0
"""


@dataclass
class Entorno:
    remoto: Path
    clon: Path
    bin: Path
    log: Path


def _git(cwd: Path, *args: str) -> str:
    resultado = subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )
    return resultado.stdout.strip()


def crear_entorno(tmp: Path) -> Entorno:
    remoto = tmp / "remoto.git"
    clon = tmp / "clon"
    _git(tmp, "init", "--bare", "-b", "main", str(remoto))
    _git(tmp, "clone", str(remoto), str(clon))
    (clon / "a.txt").write_text("a")
    _git(clon, "add", ".")
    _git(clon, "commit", "-m", "base")
    _git(clon, "push", "origin", "HEAD:main")
    _git(clon, "fetch", "origin")
    bin_dir = tmp / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(GH_FALSO)
    gh.chmod(0o755)
    return Entorno(remoto, clon, bin_dir, tmp / "gh.log")


def commit_en_rama(env: Entorno, rama: str, nombre: str = "x") -> None:
    existe = (
        subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", f"refs/heads/{rama}"],
            cwd=env.clon,
            check=False,
        ).returncode
        == 0
    )
    if existe:
        _git(env.clon, "checkout", rama)
    else:
        _git(env.clon, "checkout", "-b", rama, "main")
    (env.clon / f"{nombre}.txt").write_text(nombre)
    _git(env.clon, "add", ".")
    _git(env.clon, "commit", "-m", f"trabajo {nombre}")
    _git(env.clon, "checkout", "main")


def ramas_remotas(env: Entorno) -> set[str]:
    salida = _git(
        env.clon,
        f"--git-dir={env.remoto}",
        "for-each-ref",
        "--format=%(refname:short)",
        "refs/heads",
    )
    return set(salida.split())


def rescatar(
    env: Entorno,
    historia: str = "517",
    remoto: str | None = None,
    pr_existe: str = "",
    rama: str | None = None,
) -> subprocess.CompletedProcess[str]:
    entorno = {
        **os.environ,
        "PATH": f"{env.bin}{os.pathsep}{os.environ['PATH']}",
        "GH_LOG": str(env.log),
        "GH_TOKEN": TOKEN,
        "REPO": "o/r",
        "RUN_URL": "https://example.test/run/1",
        "REMOTE_URL": remoto or str(env.remoto),
        "GH_PR_EXISTE": pr_existe,
    }
    return subprocess.run(
        ["bash", str(SCRIPT), *(["--rama", rama] if rama is not None else [historia])],
        cwd=env.clon,
        env=entorno,
        capture_output=True,
        text=True,
        check=False,
    )


def llamadas_gh(env: Entorno) -> list[str]:
    return env.log.read_text().splitlines() if env.log.exists() else []


# --- workflow y documentos (texto, sin dependencia de YAML) -------------------------------------


def pasos_job_desarrollar() -> list[str]:
    texto = (RAIZ / ".github" / "workflows" / "desarrollar.yml").read_text(encoding="utf-8")
    job = re.search(r"^  desarrollar:\n(.*?)^  pendientes:", texto, re.MULTILINE | re.DOTALL)
    assert job
    cuerpo = job.group(1)
    steps = cuerpo.split("\n    steps:\n", 1)[1]
    return re.split(r"^      - ", steps, flags=re.MULTILINE)[1:]


def texto_workflow(nombre: str) -> str:
    return (RAIZ / ".github" / "workflows" / nombre).read_text(encoding="utf-8")

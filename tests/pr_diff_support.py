"""Diff de la rama contra `origin/main` para los criterios «esta PR no toca X»."""

import os
import subprocess
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
# Lo que cambia una PR de datos de un paso local (p. ej. la regeneración @4, PR #924): la
# publicación, los traslados y decisiones de `curated/`, y tests o documentación que la acompañan.
_DE_UNA_PASADA_DE_DATOS = ("site/datos/", "curated/", "tests/", "docs/")


def es_pasada_de_datos() -> bool:
    """True si la rama tiene diff contra `origin/main` y solo toca datos publicados, `curated/`,
    tests o docs: los criterios de una historia del visor del tipo «sin cambios en `site/datos/`»
    se refieren a su propia PR, no a una regeneración posterior de los datos."""
    cambios = subprocess.run(
        ["git", "diff", "--name-only", "origin/main...HEAD"],
        capture_output=True,
        text=True,
        cwd=RAIZ,
        check=False,
    )
    if cambios.returncode != 0:
        return False
    ficheros = [f for f in cambios.stdout.split() if f]
    return bool(ficheros) and all(f.startswith(_DE_UNA_PASADA_DE_DATOS) for f in ficheros)


def rama_actual() -> str:
    """Rama de la PR: `GITHUB_HEAD_REF` en CI, `git branch --show-current` en local."""
    en_ci = os.environ.get("GITHUB_HEAD_REF", "")
    if en_ci:
        return en_ci
    salida = subprocess.run(
        ["git", "branch", "--show-current"], capture_output=True, text=True, cwd=RAIZ, check=False
    )
    return salida.stdout.strip()


def es_rama_de_la_historia(n: int) -> bool:
    return rama_actual().startswith(f"claude/historia-{n}-")


def diff_de_la_historia(n: int, *rutas: str) -> list[str] | None:
    """Ficheros que cambia la rama contra `origin/main` (limitados a `rutas` si se dan), solo si
    la rama actual es la de la historia `n`. Un criterio «esta PR no toca X» solo vale en la PR
    de su historia: en cualquier otra devuelve `[]`. `None` si no hay `origin/main` que comparar
    (el llamador decide si salta el test)."""
    if not es_rama_de_la_historia(n):
        return []
    orden = ["git", "diff", "--name-only", "origin/main...HEAD"]
    if rutas:
        orden += ["--", *rutas]
    cambios = subprocess.run(orden, capture_output=True, text=True, cwd=RAIZ, check=False)
    if cambios.returncode != 0:
        return None
    return [f for f in cambios.stdout.split() if f]

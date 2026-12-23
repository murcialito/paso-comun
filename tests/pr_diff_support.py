"""Diff de la rama contra `origin/main` para los criterios «esta PR no toca X»."""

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

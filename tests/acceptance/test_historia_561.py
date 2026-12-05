# ruff: noqa: E501  (los docstrings copian el texto literal de los criterios)
"""Aceptación de la historia #561: rescate de rama en Corregir y Actualizar rama."""

from pathlib import Path

import pytest

from tests.test_rescatar_rama import (
    escenario_rama_push_falla_comenta_en_la_pr,
    escenario_rama_sin_pr_no_la_abre,
    escenario_rama_sube_sin_crear_pr,
)
from tests.test_workflow_corregir import (
    comprobar_actualizar_rama,
    comprobar_corregir,
    comprobar_proceso,
)

pytestmark = pytest.mark.acceptance


def test_ca1_corregir_sube_los_commits_pendientes() -> None:
    """Dado `corregir.yml`, cuando se lee su job del agente, entonces tras el agente hay un paso `if: always()` con `GH_TOKEN: ${{ github.token }}` que sube los commits locales pendientes de la rama de la PR (la que sale del job `comprobar`), sin abrir PR nueva."""
    comprobar_corregir()


def test_ca2_actualizar_rama_sube_los_commits_pendientes() -> None:
    """Dado `actualizar-rama.yml`, lo mismo para su rama."""
    comprobar_actualizar_rama()


def test_ca3_rama_sube_no_toca_pr_y_no_falla(tmp_path: Path) -> None:
    """Dado `rescatar_rama.sh` en modo `--rama <nombre>`, cuando hay commits sin subir, entonces los sube; si la rama ya tiene PR no la toca; si el push falla, sale con 0 y lo comenta en la PR."""
    for nombre, escenario in (
        ("sube", escenario_rama_sube_sin_crear_pr),
        ("sin_pr", escenario_rama_sin_pr_no_la_abre),
        ("falla", escenario_rama_push_falla_comenta_en_la_pr),
    ):
        (tmp_path / nombre).mkdir()
        escenario(tmp_path / nombre)


def test_ca4_push_rechazado_se_comenta_en_la_pr(tmp_path: Path) -> None:
    """Dado un merge de `main` que toca `.github/workflows/` en la rama (Actualizar rama), cuando el push con `github.token` falla por falta del permiso `workflows`, entonces el paso lo dice en un comentario de la PR y no oculta el fallo del agente."""
    escenario_rama_push_falla_comenta_en_la_pr(tmp_path)
    # El script sale con 0 (no enmascara el resultado del agente: el paso no cambia el estado del job).
    comprobar_actualizar_rama()


def test_ca5_proceso_recoge_el_rescate() -> None:
    """Dado `docs/proceso.md`, cuando se lee, entonces recoge que Corregir y Actualizar rama tienen el mismo rescate y su límite."""
    comprobar_proceso()

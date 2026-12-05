# ruff: noqa: E501  (los docstrings copian el texto literal de los criterios)
"""Aceptación de la historia #517: rescate del trabajo cuando caduca el token de GitHub."""

from pathlib import Path

import pytest

from tests.test_rescatar_rama import (
    escenario_nada_que_subir,
    escenario_pr_existente,
    escenario_push_falla,
    escenario_sube_y_abre_borrador,
    escenario_varias_ramas,
)
from tests.test_workflow_desarrollar import (
    comprobar_agente,
    comprobar_documentos,
    comprobar_paso_de_rescate,
)

pytestmark = pytest.mark.acceptance


def test_ca1_sube_la_rama_con_commits_pendientes(tmp_path: Path) -> None:
    """Dado un checkout con una rama local `claude/historia-<n>-<slug>` con commits que no están en `origin`, cuando se ejecuta
    `.github/scripts/rescatar_rama.sh <n>` con un token válido, entonces la rama se sube a `origin` con esos commits y el
    script imprime la rama y el número de commits subidos."""
    escenario_sube_y_abre_borrador(tmp_path)


def test_ca2_pr_en_borrador_sin_closes(tmp_path: Path) -> None:
    """Dado ese mismo caso y que no existe PR de la rama, cuando se ejecuta el rescate, entonces abre una PR en borrador
    cuyo cuerpo dice que es un rescate automático, `Historia #<n>` (sin `Closes`) y enlace al run. Si la PR ya existe, no
    abre otra ni cambia su estado de borrador a lista."""
    (tmp_path / "nueva").mkdir()
    (tmp_path / "existente").mkdir()
    escenario_sube_y_abre_borrador(tmp_path / "nueva")
    escenario_pr_existente(tmp_path / "existente")


def test_ca3_sin_commits_nuevos_no_hace_nada(tmp_path: Path) -> None:
    """Dado que la rama local no tiene commits nuevos respecto a `origin` (o no hay rama `claude/historia-<n>-*`), cuando
    se ejecuta el rescate, entonces no hace nada, sale con 0 y lo dice."""
    escenario_nada_que_subir(tmp_path)


def test_ca4_varias_ramas_sin_tocar_otras(tmp_path: Path) -> None:
    """Dado que existen varias ramas locales `claude/historia-<n>-*`, cuando se ejecuta el rescate, entonces sube cada una
    con commits pendientes, sin tocar ramas de otras historias ni `main`."""
    escenario_varias_ramas(tmp_path)


def test_ca5_fallo_de_push_sale_con_cero_y_avisa(tmp_path: Path) -> None:
    """Dado que el push falla, cuando se ejecuta el rescate, entonces sale con 0, escribe en stderr el motivo sin volcar
    el token y comenta en la issue de la historia que hay trabajo local sin subir y por qué."""
    escenario_push_falla(tmp_path)


def test_ca6_paso_de_rescate_en_desarrollar_yml() -> None:
    """Dado `desarrollar.yml`, cuando se lee el job `desarrollar`, entonces hay un paso de rescate con `if: always()`,
    después del agente y antes de «Devolver la historia a la cola…» y de «Devolver a la cola una historia sin terminar»,
    con `GH_TOKEN: ${{ github.token }}`, que llama a `rescatar_rama.sh "$HISTORIA"`."""
    comprobar_paso_de_rescate()


def test_ca7_instrucciones_del_desarrollador() -> None:
    """Dado `.claude/agents/desarrollador.md`, cuando se lee, entonces pide subir la rama y abrir la PR en borrador al
    primer commit con trabajo útil, no pasar la batería completa en el runner y terminar de inmediato ante un 401, sin
    contradecir «Si te llaman para corregir»."""
    comprobar_agente()


def test_ca8_proceso_y_lecciones() -> None:
    """Dado `docs/proceso.md`, cuando se lee, entonces describe el rescate y la política de tests locales; y
    `docs/lessons/LESSONS.md` tiene una lección sobre el token que caduca a la hora."""
    comprobar_documentos()


@pytest.mark.integration
def test_ca9_el_commit_llega_al_remoto_bare(tmp_path: Path) -> None:
    """[integración, local] Dado un clon local con un remoto bare y un commit sin subir, cuando se ejecuta el script real
    contra el remoto (no la API de GitHub), entonces el commit llega al remoto."""
    escenario_sube_y_abre_borrador(tmp_path)

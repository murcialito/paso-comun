# ruff: noqa: E501
"""Paso de rescate de `corregir.yml` y `actualizar-rama.yml` (historia #561). Comprobación textual, sin YAML."""

import re

from tests.rescate_support import RAIZ, texto_workflow

RESCATE = "Rescatar el trabajo commiteado"


def _paso(texto: str) -> str:
    pasos = re.split(r"^      - ", texto, flags=re.MULTILINE)
    elegidos = [p for p in pasos if RESCATE in p]
    assert len(elegidos) == 1
    return elegidos[0]


def _comprobar(nombre: str, rama: str, siguiente: str | None) -> None:
    texto = texto_workflow(nombre)
    paso = _paso(texto)
    assert "if: always()" in paso
    assert "GH_TOKEN: ${{ github.token }}" in paso
    assert f"RAMA: {rama}" in paso
    assert 'rescatar_rama.sh --rama "$RAMA"' in paso
    assert "pr create" not in paso
    assert texto.index("anthropics/claude-code-action") < texto.index(RESCATE)
    if siguiente is not None:
        assert texto.index(RESCATE) < texto.index(siguiente)


def comprobar_corregir() -> None:
    _comprobar(
        "corregir.yml",
        "${{ needs.comprobar.outputs.rama }}",
        "Avisar si la corrección no cambió nada",
    )


def comprobar_actualizar_rama() -> None:
    _comprobar("actualizar-rama.yml", "${{ steps.pr.outputs.rama }}", None)


def comprobar_proceso() -> None:
    proceso = (RAIZ / "docs" / "proceso.md").read_text(encoding="utf-8")
    assert "Corregir y Actualizar rama" in proceso and "--rama" in proceso
    assert "(#561)" in proceso
    assert "Corregir y Actualizar rama no lo tienen aún" not in proceso


def test_corregir_tiene_el_rescate() -> None:
    comprobar_corregir()


def test_actualizar_rama_tiene_el_rescate() -> None:
    comprobar_actualizar_rama()


def test_proceso_recoge_el_rescate() -> None:
    comprobar_proceso()

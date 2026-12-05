# ruff: noqa: E501
"""Paso de rescate de `desarrollar.yml` y textos de proceso (historia #517). Comprobación textual, sin YAML."""

from tests.rescate_support import RAIZ, pasos_job_desarrollar

RESCATE = "Rescatar el trabajo commiteado"


def _indice(pasos: list[str], clave: str) -> int:
    for i, paso in enumerate(pasos):
        if clave in paso:
            return i
    raise AssertionError(f"falta el paso {clave!r}")


def comprobar_paso_de_rescate() -> None:
    pasos = pasos_job_desarrollar()
    i = _indice(pasos, RESCATE)
    assert _indice(pasos, "anthropics/claude-code-action") < i
    assert i < _indice(pasos, "Devolver la historia a la cola si el agente falla")
    assert i < _indice(pasos, "Devolver a la cola una historia sin terminar")
    paso = pasos[i]
    assert "if: always()" in paso
    assert "GH_TOKEN: ${{ github.token }}" in paso
    assert 'rescatar_rama.sh "$HISTORIA"' in paso


def comprobar_agente() -> None:
    texto = (RAIZ / ".claude" / "agents" / "desarrollador.md").read_text(encoding="utf-8")
    assert "al primer commit con trabajo útil" in texto
    assert "tras cada commit" in texto
    assert "No pases `uv run pytest` ni `uv run pytest -m acceptance` completos" in texto
    assert "tests/acceptance/test_historia_<n>.py" in texto
    assert "401" in texto and "Bad credentials" in texto and "termina de inmediato" in texto
    assert "## Si te llaman para corregir" in texto


def comprobar_documentos() -> None:
    proceso = (RAIZ / "docs" / "proceso.md").read_text(encoding="utf-8")
    assert "rescatar_rama.sh" in proceso and "github.token" in proceso
    assert "borrador" in proceso and "no dispara CI" in proceso and ".github/workflows/" in proceso
    assert "Tests locales del desarrollador" in proceso
    lecciones = (RAIZ / "docs" / "lessons" / "LESSONS.md").read_text(encoding="utf-8")
    assert "Historia #517" in lecciones and "caduca a la hora" in lecciones


def test_paso_de_rescate_en_el_job() -> None:
    comprobar_paso_de_rescate()


def test_instrucciones_del_desarrollador() -> None:
    comprobar_agente()


def test_proceso_y_lecciones() -> None:
    comprobar_documentos()

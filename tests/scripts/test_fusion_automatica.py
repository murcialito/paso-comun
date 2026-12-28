"""`scripts/fusion_automatica.py`: casos de detalle con datos construidos aquí."""

import importlib.util
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _modulo() -> Any:
    spec = importlib.util.spec_from_file_location(
        "fusion_automatica_unit", ROOT / "scripts" / "fusion_automatica.py"
    )
    assert spec is not None and spec.loader is not None
    modulo = importlib.util.module_from_spec(spec)
    sys.modules["fusion_automatica_unit"] = modulo
    spec.loader.exec_module(modulo)
    return modulo


M = _modulo()


def _dia(n: int) -> datetime:
    return datetime(2026, 1, n, tzinfo=UTC)


@pytest.mark.parametrize(
    ("cuerpo", "rama", "esperado"),
    [
        ("Closes #12", "otra", [12]),
        ("fixes: #3 y resolved #4", "otra", [3, 4]),
        ("Ver #9", "claude/historia-7-x", [7]),
        ("Ver #9", "decisiones-backoffice", []),
    ],
)
def test_historias_de_la_pr(cuerpo: str, rama: str, esperado: list[int]) -> None:
    assert M.historias(cuerpo, rama) == esperado


def test_un_veredicto_posterior_de_cambios_anula_el_aprobado() -> None:
    comentarios = [
        M.Comentario("Revisión: APROBADO", "OWNER", _dia(2)),
        M.Comentario("Revisión: CAMBIOS\n1. x", "OWNER", _dia(3)),
    ]
    assert not M.aprobada_por_revisor(comentarios, _dia(1))


def test_un_aprobado_de_un_tercero_no_cuenta() -> None:
    comentarios = [M.Comentario("Revisión: APROBADO", "NONE", _dia(2))]
    assert not M.aprobada_por_revisor(comentarios, _dia(1))


def test_gh_que_falla_o_no_existe_es_error_de_lectura(monkeypatch: pytest.MonkeyPatch) -> None:
    def sin_gh(*_: Any, **__: Any) -> None:
        raise FileNotFoundError("gh")

    monkeypatch.setattr(M.subprocess, "run", sin_gh)
    with pytest.raises(M.LecturaError):
        M.ejecutar_gh(["api", "x"])


def test_respuesta_que_no_es_json_es_error_de_lectura() -> None:
    def gh(_: Sequence[str]) -> str:
        return "<html>"

    with pytest.raises(M.LecturaError):
        M.leer(1, gh)

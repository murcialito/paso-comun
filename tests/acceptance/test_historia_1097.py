"""Historia #1097: fusión automática en verde fuera de curated/.

Todo con un `gh` falso y datos construidos aquí: sin red y sin tocar ninguna PR.
"""

import importlib.util
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SHA = "a" * 40


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "fusion_automatica_1097", RAIZ / "scripts" / "fusion_automatica.py"
    )
    assert spec is not None and spec.loader is not None
    modulo = importlib.util.module_from_spec(spec)
    sys.modules["fusion_automatica_1097"] = modulo
    spec.loader.exec_module(modulo)
    return modulo


S = _script()


class GhFalso:
    def __init__(
        self,
        ficheros: list[dict[str, str]] | None = None,
        *,
        talla: str = "talla:s",
        etiquetas: Sequence[str] = (),
        comentarios: list[dict[str, str]] | None = None,
        estado: str = "open",
        borrador: bool = False,
        base: str = "main",
        cambiados: int | None = None,
        falla: str | None = None,
    ) -> None:
        self.ficheros = ficheros or [{"filename": "src/parcel_intel/domain/x.py"}]
        self.talla = talla
        self.etiquetas = etiquetas
        self.comentarios = comentarios or []
        self.pr = {
            "state": estado,
            "draft": borrador,
            "base": {"ref": base},
            "head": {"sha": SHA, "ref": "claude/historia-5-x"},
            "body": "Closes #5",
            "labels": [{"name": e} for e in etiquetas],
            "changed_files": len(self.ficheros) if cambiados is None else cambiados,
        }
        self.falla = falla
        self.llamadas: list[list[str]] = []

    def __call__(self, argumentos: Sequence[str]) -> str:
        self.llamadas.append(list(argumentos))
        if argumentos[0] == "pr":
            return ""
        ruta = argumentos[1].split("?")[0].removeprefix("repos/murcialito/paso-comun/")
        if ruta == self.falla:
            raise S.LecturaError(ruta)
        if ruta == "pulls/9":
            return json.dumps(self.pr)
        if ruta == "pulls/9/files":
            assert "--paginate" in argumentos
            return "".join(json.dumps(f) + "\n" for f in self.ficheros)
        if ruta == f"commits/{SHA}":
            return json.dumps({"commit": {"committer": {"date": "2026-01-02T00:00:00Z"}}})
        if ruta == "issues/5":
            return json.dumps({"labels": [{"name": self.talla}] if self.talla else []})
        assert ruta == "issues/9/comments"
        return "".join(json.dumps(c) + "\n" for c in self.comentarios)

    def fusiones(self) -> list[list[str]]:
        return [ll for ll in self.llamadas if ll[:2] == ["pr", "merge"]]


def _aprobado(fecha: str) -> list[dict[str, str]]:
    return [{"body": "Revisión: APROBADO", "author_association": "OWNER", "created_at": fecha}]


def _responde(gh: GhFalso, capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str]:
    codigo = S.main(["9", *args], gh)
    return codigo, capsys.readouterr().out


@pytest.mark.parametrize(
    "fichero",
    [
        {"filename": "curated/x.json"},
        {"filename": "site/index.html"},
        {"filename": ".github/workflows/ci.yml"},
        {"filename": "infra/docker-compose.yml"},
        {"filename": ".claude/agents/revisor.md"},
        {"filename": "pyproject.toml"},
        {"filename": "scripts/elegir_aceptaciones.py"},
        {"filename": "CLAUDE.md"},
        {"filename": "scripts/fusion_automatica.py"},
        {"filename": "docs/y.json", "previous_filename": "curated/y.json", "status": "renamed"},
        {"filename": "site/viejo.js", "status": "removed"},
    ],
)
def test_ca1_rutas_excluidas(fichero: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    """Dada la lista de ficheros de una PR, cuando alguno está bajo `curated/`, `site/`,
    `.github/workflows/`, `infra/` o `.claude/`, o es `CLAUDE.md`, `pyproject.toml`,
    `scripts/elegir_aceptaciones.py` o el propio comprobador, entonces el
    comprobador responde que no se fusiona sola y nombra las rutas; cuenta también el nombre
    anterior de un fichero renombrado y los borrados."""
    codigo, salida = _responde(GhFalso([fichero]), capsys)
    assert codigo == 1 and salida.startswith("no:")
    excluida = fichero.get("previous_filename", fichero["filename"])
    assert excluida in salida


def test_ca2_pr_de_bajo_riesgo(capsys: pytest.CaptureFixture[str]) -> None:
    """Dada una PR sin esas rutas, abierta, no borrador, contra `main`, sin etiquetas `veto` ni
    `pendiente-local`, y que no requiere revisión, cuando la sesión principal ejecuta el
    comprobador, entonces responde que sí."""
    codigo, salida = _responde(GhFalso(), capsys)
    assert codigo == 0 and salida.startswith("sí")
    for gh in (
        GhFalso(estado="closed"),
        GhFalso(borrador=True),
        GhFalso(base="claude/otra"),
        GhFalso(etiquetas=["veto"]),
        GhFalso(etiquetas=["pendiente-local"]),
    ):
        codigo, salida = _responde(gh, capsys)
        assert codigo == 1 and salida.startswith("no:")


@pytest.mark.parametrize(
    ("talla", "ficheros", "args"),
    [
        ("talla:l", None, ()),
        ("talla:s", [{"filename": "docs/adr/0001-x.md"}], ()),
        ("talla:s", None, ("--toca-principios",)),
    ],
)
def test_ca3_espera_al_revisor(
    talla: str,
    ficheros: list[dict[str, str]] | None,
    args: tuple[str, ...],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Dada una PR de historia `talla:l`, que añade o cambia un fichero de `docs/adr/`, o marcada
    por quien lanza el comprobador como que toca principios (titularidad, textos públicos,
    licencias, aprobación humana), cuando no hay un `APROBADO` del revisor posterior al último
    commit, entonces responde que no."""
    for comentarios in ([], _aprobado("2026-01-01T00:00:00Z")):
        gh = GhFalso(ficheros, talla=talla, comentarios=comentarios)
        codigo, salida = _responde(gh, capsys, *args)
        assert codigo == 1 and "APROBADO" in salida
    gh = GhFalso(ficheros, talla=talla, comentarios=_aprobado("2026-01-03T00:00:00Z"))
    assert _responde(gh, capsys, *args)[0] == 0


@pytest.mark.parametrize(
    "gh",
    [
        GhFalso(falla="pulls/9"),
        GhFalso(falla="pulls/9/files"),
        GhFalso(falla="issues/5"),
        GhFalso(falla=f"commits/{SHA}"),
        GhFalso(falla="issues/9/comments"),
        GhFalso(cambiados=3001),
        GhFalso(talla=""),
    ],
)
def test_ca4_falla_cerrado(gh: GhFalso, capsys: pytest.CaptureFixture[str]) -> None:
    """Dado que no se puede leer la PR, sus ficheros (lista completa, paginada), sus etiquetas o la
    issue de la historia, entonces responde que no (falla cerrado)."""
    codigo, salida = _responde(gh, capsys, "--activar")
    assert codigo == 1 and salida.startswith("no:")
    assert gh.fusiones() == []


def test_ca5_activa_solo_con_si(capsys: pytest.CaptureFixture[str]) -> None:
    """Dada una respuesta «sí», entonces se activa con `gh pr merge <pr> --auto --squash
    --delete-branch` sobre el commit comprobado; con «no», no se ejecuta ningún merge. Solo la
    sesión principal; ningún subagente ni workflow."""
    sin_activar = GhFalso()
    assert _responde(sin_activar, capsys)[0] == 0
    assert sin_activar.fusiones() == []

    si = GhFalso()
    assert _responde(si, capsys, "--activar")[0] == 0
    (orden,) = si.fusiones()
    assert orden[:3] == ["pr", "merge", "9"]
    assert {"--auto", "--squash", "--delete-branch"} <= set(orden)
    assert orden[orden.index("--match-head-commit") + 1] == SHA

    no = GhFalso([{"filename": "curated/x.json"}])
    assert _responde(no, capsys, "--activar")[0] == 1
    assert no.fusiones() == []

    for workflow in (RAIZ / ".github" / "workflows").glob("*.yml"):
        assert "fusion_automatica" not in workflow.read_text(encoding="utf-8"), workflow.name


def _leer(ruta: str) -> str:
    return (RAIZ / ruta).read_text(encoding="utf-8")


def test_ca6_desactivar_antes_de_anadir_commits() -> None:
    """Dada una PR con auto-merge activado a la que se van a añadir commits, entonces la sesión
    principal lo desactiva antes (`gh pr merge <pr> --disable-auto`) y vuelve a comprobar
    después."""
    skill = _leer(".claude/skills/historia/SKILL.md")
    assert "gh pr merge <pr> --disable-auto" in skill
    assert "vuelve a comprobar" in skill


def test_ca7_documentacion() -> None:
    """Dada la documentación, entonces `CLAUDE.md`, `.claude/skills/historia/SKILL.md`,
    `docs/proceso.md` (incluido el estado real del ruleset) y una enmienda al ADR 0118 recogen
    la regla y las exclusiones; `curated/` lo sigue fusionando siempre el fundador."""
    adr = _leer("docs/adr/0118-desarrollo-local-con-subagentes-agentes-de-actions-en-pausa.md")
    textos = {
        "CLAUDE.md": _leer("CLAUDE.md"),
        "SKILL.md": _leer(".claude/skills/historia/SKILL.md"),
        "proceso.md": _leer("docs/proceso.md"),
        "ADR 0118": adr.split("## Enmienda", 1)[1],
    }
    for nombre, texto in textos.items():
        for esperado in (
            "fusion_automatica.py",
            "`curated/`",
            "`site/`",
            "`.github/workflows/`",
            "`infra/`",
            "`.claude/`",
            "`pyproject.toml`",
            "`scripts/elegir_aceptaciones.py`",
            "`CLAUDE.md`",
        ):
            assert esperado in texto, f"{nombre}: {esperado}"
    assert "required_status_checks" in textos["proceso.md"]
    assert "solo tiene `non_fast_forward` y `deletion`" not in textos["proceso.md"]

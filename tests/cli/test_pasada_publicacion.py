"""Cableado de `pasada-publicacion` (historia #1096): pasos sobre los casos de uso, adapter de
git sobre un repo temporal y lanzador de `gh`. Sin red y sin `data/` real."""

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from parcel_intel.adapters.git.workspace import SubprocessGitWorkspace
from parcel_intel.adapters.private_data.gh_republication import GhCliRepublicationLauncher
from parcel_intel.adapters.private_data.gh_store import CommandResult
from parcel_intel.application.prepare_backoffice_release import ArmingFailure, PreparationResult
from parcel_intel.cli import main
from parcel_intel.cli.pasada import CliPublicationSteps
from parcel_intel.ports.errors import GitWorkspaceError
from tests.fixtures.publicacion_entrada.generar import INE, write_derived, write_published


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        check=True,
        capture_output=True,
    )


def test_estado_de_git(tmp_path: Path) -> None:
    origin, repo = tmp_path / "origin", tmp_path / "repo"
    origin.mkdir()
    _git(origin, "init", "--initial-branch=main")
    (origin / "site").mkdir()
    (origin / "site" / "a.json").write_text("1")
    _git(origin, "add", ".")
    _git(origin, "commit", "-m", "x")
    _git(tmp_path, "clone", str(origin), str(repo))
    workspace = SubprocessGitWorkspace(repo)
    workspace.fetch()
    assert workspace.current_branch() == "main"
    assert workspace.head_commit() == workspace.remote_main_commit()
    assert workspace.pending_changes(("src", "site", "curated")) == ()
    (repo / "site" / "a.json").write_text("2")
    (repo / "site" / "nuevo ñ.json").write_text("3")
    (repo / "fuera.txt").write_text("4")
    assert set(workspace.pending_changes(("site",))) == {"site/a.json", "site/nuevo ñ.json"}


def test_git_fuera_de_un_repo_falla_sin_detalles(tmp_path: Path) -> None:
    with pytest.raises(GitWorkspaceError):
        SubprocessGitWorkspace(tmp_path / "no").head_commit()


@pytest.mark.parametrize("returncode", [0, 1])
def test_lanzador_de_la_republicacion(returncode: int) -> None:
    calls: list[list[str]] = []

    def runner(args: Any, **kwargs: Any) -> CommandResult:
        calls.append(list(args))
        return CommandResult(returncode, b"", b"detalle")

    launcher = GhCliRepublicationLauncher(main.PRIVATE_DATA_REPO, runner)
    assert launcher.launch() is (returncode == 0)
    assert (
        " ".join(calls[0])
        == launcher.command
        == (
            "gh workflow run republicar-decisiones.yml "
            "-R murcialito/paso-comun-datos -f forzar=true"
        )
    )


def test_publicar_discrepancias_nombra_el_municipio_sin_rutas(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fake(args: Any) -> int:
        print("publicado data/derived/x")
        print("ERROR 28043: data/derived/discrepancias", file=sys.stderr)
        return 1

    monkeypatch.setattr(main, "_publicar_discrepancias", fake)
    assert CliPublicationSteps().publish_discrepancies(("28013", "28043")) == ("28043",)
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize(("no_approved", "ok"), [(True, True), (False, False)])
def test_publicar_candidatos_sin_aprobados_no_es_fallo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, no_approved: bool, ok: bool
) -> None:
    monkeypatch.chdir(tmp_path)
    candidates = Path("data/derived/candidatos/interno")
    candidates.mkdir(parents=True)
    (candidates / "28043.geojson").write_text("{}")
    Path("site/datos").mkdir(parents=True)
    result = SimpleNamespace(
        measurement_error=None, failures=(SimpleNamespace(no_approved=no_approved),)
    )
    monkeypatch.setattr(
        main,
        "build_publish_candidates_use_case",
        lambda *a, **k: SimpleNamespace(execute=lambda codes: result),
    )
    assert CliPublicationSteps().publish_candidates("28043") is ok
    assert not Path("site/datos/indice.json").exists()  # nada que borrar: no se toca


def test_armado_sobre_un_temporal(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def fake(*args: Any, **kwargs: Any) -> Any:
        seen["salida"] = args[4]

        def execute(candidates: Any, indicios: Any) -> PreparationResult:
            seen["codigos"] = (candidates, indicios)
            return PreparationResult(
                "armado", arming_failures=(ArmingFailure("candidatos", "28043", 3),)
            )

        return SimpleNamespace(execute=execute)

    monkeypatch.setattr(main, "build_prepare_backoffice_release", fake)
    assert CliPublicationSteps().check_assembly(("28043",)) == ("armado candidatos 28043",)
    assert seen["codigos"] == (("28043",), tuple(main.AMBITO_HITO_INE))
    assert "data" not in Path(seen["salida"]).parts


def test_ensayo_sobre_los_miembros_locales_sin_tocar_lo_publicado(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    write_derived(Path("data/derived"), INE, optional=False)
    write_published(Path("site/datos"))
    index = Path("site/datos") / "indice.json"
    before = {p: p.read_bytes() for p in Path("site/datos").rglob("*") if p.is_file()}
    written: list[Path] = []

    def discrepancies(*args: Any, **kwargs: Any) -> Any:
        site = args[3]

        def execute(codes: Any) -> Any:
            revisables = kwargs["revisables_dir"]
            revisables.mkdir(parents=True, exist_ok=True)
            (revisables / f"{INE}.geojson").write_bytes(b'{"features": []}')
            if written:
                document = json.loads((site / index.name).read_text())
                document["municipios"] = []
                (site / index.name).write_text(json.dumps(document))
            return SimpleNamespace(failures=())

        return SimpleNamespace(execute=execute)

    monkeypatch.setattr(main, "build_publish_discrepancies_use_case", discrepancies)
    steps = CliPublicationSteps()
    assert steps.rehearse(INE, "a" * 40) is None
    written.append(index)
    assert steps.rehearse(INE, "a" * 40) is not None
    assert {p: p.read_bytes() for p in Path("site/datos").rglob("*") if p.is_file()} == before


def test_ensayo_sin_entrada_completa(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert CliPublicationSteps().rehearse(INE, "a" * 40) == "entrada_incompleta"


def test_hay_cruces_solo_con_fichero(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    # Carpeta propia: la de por defecto de los tests (conftest) es de sesión y otro test puede
    # haber dejado ya un `28043.json` según el orden del fragmento.
    monkeypatch.setattr(main, "DEFAULT_CROSSINGS_DIR", tmp_path / "cruces")
    steps = CliPublicationSteps()
    assert not steps.has_crossings("28043")
    folder = main.DEFAULT_CROSSINGS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "28043.json").write_text("{}")
    assert steps.has_crossings("28043")

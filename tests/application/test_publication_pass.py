"""Orden y paradas del caso de uso de `pasada-publicacion` (historia #1096)."""

from parcel_intel.application.publication_pass import PublicationPassUseCase
from parcel_intel.ports.errors import GitWorkspaceError
from tests.publication_pass_doubles import FakeGit, FakeLauncher, FakeSteps

CODES = ("28013", "28043")


def _run(
    git: FakeGit, steps: FakeSteps, launcher: FakeLauncher
) -> tuple[int, list[str], list[str]]:
    out: list[str] = []
    err: list[str] = []
    use_case = PublicationPassUseCase(
        git, steps, launcher, out.append, err.append, no_access_message="sin acceso"
    )
    return use_case.execute(CODES), out, err


def test_orden_completo_de_la_pasada() -> None:
    steps = FakeSteps()
    steps.crossings = {"28043"}
    launcher = FakeLauncher()
    code, _, err = _run(FakeGit(), steps, launcher)
    assert code == 0 and not err and launcher.launched == 1
    assert steps.names() == [
        "discrepancias",
        "candidatos",
        "candidatos",
        "paquete",
        "armado",
        "ensayo",
        "ensayo",
        "subir-paquetes",
        "subir-cruces",
        "subir-entradas",
        "subir-historico",
    ]


def test_si_git_falla_no_publica() -> None:
    git = FakeGit()

    def boom() -> None:
        raise GitWorkspaceError()

    git.fetch = boom  # type: ignore[method-assign]
    steps = FakeSteps()
    code, _, _ = _run(git, steps, FakeLauncher())
    assert code == 1 and not steps.calls


def test_una_excepcion_al_subir_no_frena_al_resto() -> None:
    steps = FakeSteps()
    steps.raising["subir-paquetes"] = OSError("data/derived/ruta")
    launcher = FakeLauncher()
    code, _, err = _run(FakeGit(), steps, launcher)
    assert code == 1 and launcher.launched == 0
    assert steps.uploads()[-1] == "subir-historico"
    assert "queda por subir: subir-paquetes 28013, subir-paquetes 28043" in err
    assert not any("data/" in line for line in err)


def test_sin_ningun_municipio_con_indicios_sigue_sin_subir_entradas() -> None:
    steps = FakeSteps()
    steps.without_indicios = set(CODES)
    launcher = FakeLauncher()
    code, out, _ = _run(FakeGit(), steps, launcher)
    assert code == 0 and launcher.launched == 1
    assert "ensayo" not in steps.names() and "subir-entradas" not in steps.names()
    assert "28013: sin indicios publicados, no se sube entrada" in out

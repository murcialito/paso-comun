"""Historia #1096 — la pasada de publicación en un solo comando. `gh`, git y el publicador son
dobles; sin red."""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

from pathlib import Path

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.cli import pasada
from parcel_intel.domain.scope import published_codes
from parcel_intel.ports.publication_pass import UploadOutcome
from tests.publication_pass_doubles import FakeGit, FakeLauncher, FakeSteps

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
CODE = published_codes()[0]
OTHER = published_codes()[1]
REAL_STEPS = pasada.CliPublicationSteps


class World:
    def __init__(self) -> None:
        self.git = FakeGit()
        self.steps = FakeSteps()
        self.launcher = FakeLauncher()

    def run(self, *argv: str) -> int:
        args = cli._build_parser().parse_args(["pasada-publicacion", *argv])
        status: int = args.func(args)
        return status


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    w = World()
    monkeypatch.setattr(cli, "build_publication_git", lambda: w.git)
    monkeypatch.setattr(cli, "build_republication_launcher", lambda: w.launcher)
    monkeypatch.setattr(pasada, "CliPublicationSteps", lambda: w.steps)
    return w


@pytest.mark.parametrize("variable", ["CI", "GITHUB_ACTIONS"])
def test_ca1_se_niega_en_ci(world: World, monkeypatch: pytest.MonkeyPatch, variable: str) -> None:
    """CA1. Dado `CI` o `GITHUB_ACTIONS` definidas, cuando se lanza, entonces sale con 1 sin escribir ni llamar a `gh` o git, sin excepción por `GITHUB_REPOSITORY`."""
    monkeypatch.setenv(variable, "true")
    monkeypatch.setenv("GITHUB_REPOSITORY", cli.PRIVATE_DATA_REPO)
    assert world.run() == 1
    assert not world.git.calls and not world.steps.calls and world.launcher.launched == 0


@pytest.mark.parametrize(
    ("attribute", "value", "message"),
    [
        ("branch", "otra", "la rama no es `main`"),
        ("remote", "b" * 40, "`HEAD` no es `origin/main`"),
        ("dirty", ("curated/x.json",), "cambios sin commit"),
    ],
)
def test_ca2_guardas_de_git(
    world: World,
    capsys: pytest.CaptureFixture[str],
    attribute: str,
    value: object,
    message: str,
) -> None:
    """CA2. Dado que la rama no es `main`, `HEAD` no es `origin/main` (tras `fetch`) o hay cambios sin commit en `src/`, `site/` o `curated/`, entonces sale con 1 antes de publicar y dice cuál de las tres cosas falla."""
    setattr(world.git, attribute, value)
    assert world.run() == 1
    assert message in capsys.readouterr().err
    assert world.git.calls == ["fetch"] and not world.steps.calls


def test_ca3_si_publicar_cambia_site_datos_para_con_3(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Cuando las guardas pasan, ejecuta `publicar-discrepancias` y `publicar-candidatos` (un municipio sin candidatos aprobados no es fallo, como en `republicar-decisiones`). Si `site/datos` queda distinto de `HEAD`, lista los ficheros, indica que hay que llevarlos en una PR y repetir, y sale con 3 sin subir nada ni lanzar el workflow."""
    world.git.site_changes = ("site/datos/indice.json",)
    assert world.run() == 3
    out = capsys.readouterr().out
    assert "site/datos/indice.json" in out and "PR" in out and "vuelve a lanzar" in out
    assert world.steps.names()[0] == "discrepancias"
    assert world.steps.names().count("candidatos") == len(published_codes())
    assert not world.steps.uploads() and world.launcher.launched == 0


@pytest.mark.parametrize(
    ("attribute", "value", "expected"),
    [
        ("evidence", {CODE: "fallo"}, f"paquete-evidencia {CODE}"),
        ("assembly", (f"armado candidatos {CODE}",), f"candidatos {CODE}"),
        ("rehearsal", {CODE: "entrada_incompleta"}, f"republicar-decisiones {CODE}"),
    ],
)
def test_ca4_comprobaciones_antes_de_subir(
    world: World,
    capsys: pytest.CaptureFixture[str],
    attribute: str,
    value: object,
    expected: str,
) -> None:
    """CA4. Sin diferencias, para cada municipio genera `paquete-evidencia`, comprueba en local el armado con `preparar-despliegue-backoffice --indicios-ambito` y los paquetes generados, y ensaya `republicar-decisiones` sobre los mismos miembros que irían en la entrada (resultado esperado: `sin cambios`). Si falla la generación, el armado o el ensayo, sale con 1 nombrando el paso y el municipio, sin subir nada."""
    setattr(world.steps, attribute, value)
    assert world.run() == 1
    assert expected in capsys.readouterr().err
    assert not world.steps.uploads() and world.launcher.launched == 0


def test_ca5_orden_de_las_subidas(world: World, capsys: pytest.CaptureFixture[str]) -> None:
    """CA5. Superadas las comprobaciones, sube en este orden: paquetes de candidatos, cruces (se salta el municipio sin fichero de cruces), entradas de publicación y caché histórica. Lo que no ha cambiado dice `sin cambios`."""
    world.steps.crossings = {OTHER}
    world.steps.upload_results["subir-entradas"] = (UploadOutcome(CODE, "sin_cambios"),)
    assert world.run("--municipio", CODE, "--municipio", OTHER) == 0
    assert world.steps.uploads() == [
        "subir-paquetes",
        "subir-cruces",
        "subir-entradas",
        "subir-historico",
    ]
    assert ("subir-cruces", (OTHER,)) in world.steps.calls
    assert f"subir-entrada-publicacion {CODE}: sin cambios" in capsys.readouterr().out


def test_ca6_fallo_de_subida_sigue_y_no_lanza(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. Si alguna subida falla, sigue con el resto, termina con el resumen `queda por subir: <paso> <ine>, …`, no lanza el workflow y sale con 1. Sin acceso al repo privado sale con 1 con el mensaje fijo actual."""
    world.steps.upload_results["subir-paquetes"] = (UploadOutcome(CODE, "fallo", "motivo"),)
    assert world.run("--municipio", CODE) == 1
    assert f"queda por subir: subir-paquetes {CODE}" in capsys.readouterr().err
    assert world.steps.uploads()[-1] == "subir-historico" and world.launcher.launched == 0

    world.steps.no_access = True
    assert world.run("--municipio", CODE) == 1
    assert cli.PRIVATE_UPLOAD_NO_ACCESS in capsys.readouterr().err
    assert world.launcher.launched == 0


def test_ca7_lanza_la_republicacion(world: World, capsys: pytest.CaptureFixture[str]) -> None:
    """CA7. Si todo se ha subido, ejecuta `gh workflow run republicar-decisiones.yml -R murcialito/paso-comun-datos -f forzar=true`. Si falla, imprime ese comando para lanzarlo a mano y sale con 1. Si va bien, sale con 0 y recuerda que la PR de republicación, si la hay, la fusiona el fundador."""
    assert world.run() == 0
    assert world.launcher.launched == 1
    assert "la fusiona el fundador" in capsys.readouterr().out
    world.launcher.ok = False
    assert world.run() == 1
    assert world.launcher.command in capsys.readouterr().err


def test_ca8_sin_ids_ni_rutas_internas(
    world: World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. Ninguna salida lleva ids de candidato, referencias catastrales ni rutas internas (solo INE, recuentos y ficheros de `site/datos`)."""

    def noisy(args: object) -> int:
        print("publicado data/derived/discrepancias/interno/28043.geojson 28043-c1")
        print("ERROR 28043: data/derived/x", file=cli.sys.stderr)
        return 1

    monkeypatch.setattr(cli, "_publicar_discrepancias", noisy)
    real = REAL_STEPS.publish_discrepancies
    world.steps.publish_discrepancies = lambda codes: real(world.steps, codes)  # type: ignore[assignment,method-assign,arg-type]
    assert world.run("--municipio", "28043") == 1
    captured = capsys.readouterr()
    text = captured.out + captured.err
    assert "FALLO publicar-discrepancias 28043" in text
    assert "data/" not in text and "-c1" not in text


def test_ca9_guarda_de_tandas_y_documentacion(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA9. El comando está en `PUBLISHING_COMMANDS` (un municipio de una tanda no publicada sale con 2) y documentado en `docs/comandos.md`; `docs/runbook-backoffice.md` lo da como camino normal de la pasada."""
    assert "pasada-publicacion" in cli.PUBLISHING_COMMANDS
    monkeypatch.setattr(cli, "unpublished_codes", lambda codes: (("28900", "lote-x"),))
    cli_parser_status = world.run("--municipio", "28900")
    assert cli_parser_status == 2 and not world.git.calls
    assert "pasada-publicacion" in (ROOT / "docs/comandos.md").read_text(encoding="utf-8")
    runbook = (ROOT / "docs/runbook-backoffice.md").read_text(encoding="utf-8")
    assert "Camino normal de la pasada de publicación" in runbook


def test_ca10_la_pasada_real_solo_a_peticion_del_fundador() -> None:
    """CA10. [pendiente-local] Pasada real lanzada solo cuando el fundador la pida en la sesión. No bloquea la fusión."""
    runbook = (ROOT / "docs/runbook-backoffice.md").read_text(encoding="utf-8")
    section = runbook[runbook.index("Camino normal de la pasada de publicación") :]
    assert "solo cuando el fundador" in section[:600]

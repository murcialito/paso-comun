"""Historia #436 — armar el directorio de despliegue del backoffice (ADR 0078 §6, ADR 0080).

Paquetes generados con la fixture SINTÉTICA de #393 en `tmp_path`; el Worker es el real
(`infra/revision-worker`, solo se lee). Todas las rutas del comando apuntan a `tmp_path`.
"""

import argparse
import json
import re
import tomllib
from pathlib import Path

import pytest

from parcel_intel.adapters.evidence_packages.deployment_directory import (
    FileBackofficeDeploymentDirectory,
)
from parcel_intel.application.assemble_backoffice_deployment import (
    AssembleBackofficeDeploymentUseCase,
)
from parcel_intel.cli import main as cli
from parcel_intel.domain.evidence_package import (
    DEPLOYMENT_MAX_FILE_BYTES,
    DEPLOYMENT_MAX_FILES,
    deployment_limit_problems,
    index_package_problems,
)
from parcel_intel.ports.errors import BackofficeDeploymentRejectedError
from tests.fixtures.backoffice.ayudantes import REPO, load, run
from tests.fixtures.backoffice.generar import INE

pytestmark = pytest.mark.acceptance

WORKER = REPO / "infra" / "revision-worker"


def _tree(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _packages(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> Path:
    code, _, err = run(capsys, tmp_path)
    assert code == 0, err
    return tmp_path / "paquetes"


def _arm(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    *extra: str,
    worker: Path = WORKER,
    salida: Path | None = None,
    municipio: str | None = INE,
) -> tuple[int, str, str]:
    argv = ["armar-backoffice"]
    if municipio is not None:
        argv += ["--municipio", municipio]
    argv += [
        "--paquetes",
        str(tmp_path / "paquetes"),
        "--worker",
        str(worker),
        "--salida",
        str(salida or tmp_path / "despliegue"),
    ]
    args: argparse.Namespace = cli._build_parser().parse_args([*argv, *extra])
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def test_ca1_copia_del_worker_y_paquetes(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA1. Dado `data/derived/backoffice/paquetes/28043/` válido, cuando se ejecuta
    `armar-backoffice --municipio 28043`, entonces `data/derived/backoffice/despliegue/` contiene
    una copia byte a byte de `infra/revision-worker/wrangler.toml`, `package.json` y `src/`, y
    `public/` con los activos de `infra/revision-worker/public/` más `public/paquetes/28043/`
    (índice y paquetes), y desde ese directorio `npx wrangler@4.169.1 deploy` usa la misma
    configuración (`run_worker_first`, observabilidad apagada)."""
    packages = _packages(capsys, tmp_path)
    code, out, err = _arm(capsys, tmp_path)
    assert code == 0, err
    deployed = _tree(tmp_path / "despliegue")
    for name, data in _tree(WORKER / "src").items():
        assert deployed[f"src/{name}"] == data
    for name, data in _tree(WORKER / "public").items():
        assert deployed[f"public/{name}"] == data
    for name in ("wrangler.toml", "package.json"):
        assert deployed[name] == (WORKER / name).read_bytes()
    for name, data in _tree(packages / INE).items():
        assert deployed[f"public/paquetes/{INE}/{name}"] == data
    assert "public/paquetes/28043/indice.json" in deployed
    assert not any(n.startswith("test/") or n == "README.md" for n in deployed)
    config = tomllib.loads((tmp_path / "despliegue" / "wrangler.toml").read_text("utf-8"))
    assert config["assets"]["run_worker_first"] is True
    assert config["observability"]["enabled"] is False
    assert config["observability"]["logs"]["enabled"] is False


def test_ca2_validacion_antes_de_escribir(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA2. Antes de escribir nada se pasa `package_document_problems` a cada paquete y al
    índice. Además se comprueba que cada `fichero` del índice existe y que no sobra ninguno, y
    que el `candidate_id`, el `municipio` y el `candidate_sha256` del índice casan con los de su
    paquete. Si algo falla, sale con 1 nombrando el fichero y la ruta de la clave (nunca el
    valor), y el despliegue anterior queda intacto."""
    packages = _packages(capsys, tmp_path)
    assert _arm(capsys, tmp_path)[0] == 0
    before = _tree(tmp_path / "despliegue")
    directory = packages / INE
    index = load(directory / "indice.json")
    entries = index["candidatos"]
    assert isinstance(entries, list)
    first = directory / str(entries[0]["fichero"])
    original = first.read_bytes()

    # 1. Una clave fuera de la lista blanca (con un valor que no debe repetirse).
    document = load(first)
    document["propietario_secreto"] = "VALOR-QUE-NO-DEBE-SALIR"
    first.write_text(json.dumps(document), encoding="utf-8")
    code, _, err = _arm(capsys, tmp_path)
    assert code == 1
    assert first.name in err and "propietario_secreto" in err
    assert "VALOR-QUE-NO-DEBE-SALIR" not in err
    first.write_bytes(original)

    # 2. Un fichero del índice que no existe y uno que sobra.
    first.rename(directory / "otro.json")
    code, _, err = _arm(capsys, tmp_path)
    assert code == 1
    assert "el fichero no existe" in err and "otro.json: sobra" in err
    (directory / "otro.json").rename(first)

    # 3. candidate_sha256 que no casa.
    document = load(first)
    document["candidate_sha256"] = "0" * 64
    first.write_text(json.dumps(document), encoding="utf-8")
    code, _, err = _arm(capsys, tmp_path)
    assert code == 1 and "candidate_sha256: no casa" in err and "0" * 64 not in err
    first.write_bytes(original)

    assert _tree(tmp_path / "despliegue") == before


def test_ca2_casado_del_indice_es_puro() -> None:
    """CA2 (función pura): municipio y candidate_id que no casan, y sobrantes."""
    index: dict[str, object] = {
        "municipio": "28043",
        "candidatos": [{"candidate_id": "a", "candidate_sha256": "h", "fichero": "a.json"}],
    }
    good = {"a.json": {"candidate_id": "a", "municipio": "28043", "candidate_sha256": "h"}}
    assert index_package_problems(index, good) == ()
    bad = {"a.json": {"candidate_id": "b", "municipio": "28044", "candidate_sha256": "h"}}
    problems = index_package_problems(index, bad)
    assert any("candidate_id" in p for p in problems)
    assert any("municipio" in p for p in problems)
    assert index_package_problems({"candidatos": 3}, {}) != ()


def test_ca3_todo_o_nada_y_reproducible(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    """CA3. Todo o nada: se arma en una zona de preparación y se sustituye el directorio
    entero. Dos ejecuciones sobre las mismas entradas dan los mismos bytes."""
    _packages(capsys, tmp_path)
    assert _arm(capsys, tmp_path)[0] == 0
    first = _tree(tmp_path / "despliegue")
    (tmp_path / "despliegue" / "huerfano.txt").write_text("viejo", encoding="utf-8")
    assert _arm(capsys, tmp_path)[0] == 0
    assert _tree(tmp_path / "despliegue") == first  # lo anterior desaparece
    assert not (tmp_path / ".despliegue-preparacion").exists()
    assert not (tmp_path / ".despliegue-preparacion.anterior").exists()


def test_ca4_negativas_sin_leer_nada(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA4. Se niega (sale con 1 sin leer nada) si `--salida` está bajo `site/` o dentro de
    `infra/`, o si los activos de origen ya traen `paquetes/`."""
    _packages(capsys, tmp_path)
    monkeypatch.chdir(REPO)
    for forbidden in (REPO / "site" / "x", REPO / "infra" / "despliegue"):
        code, _, err = _arm(capsys, tmp_path, salida=forbidden)
        assert code == 1 and "nunca bajo site/" in err
        assert not forbidden.exists()
    worker = tmp_path / "worker"
    for name in ("src", "public"):
        (worker / name).mkdir(parents=True)
    (worker / "wrangler.toml").write_text("name = 'x'\n", encoding="utf-8")
    (worker / "package.json").write_text("{}\n", encoding="utf-8")
    (worker / "public" / "paquetes").mkdir()
    code, _, err = _arm(capsys, tmp_path, worker=worker)
    assert code == 1 and "public/paquetes" in err
    assert not (tmp_path / "despliegue").exists()


def test_ca5_limites_y_resumen(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    """CA5. Sale con 1 si un fichero pasa de 25 MiB o el total pasa de 20.000 ficheros. El
    resumen da el número de ficheros y los bytes por municipio."""
    _packages(capsys, tmp_path)
    code, out, err = _arm(capsys, tmp_path)
    assert code == 0, err
    assert re.search(rf"^{INE}: 5 ficheros, \d+ bytes$", out, re.MULTILINE)
    assert deployment_limit_problems({"a": DEPLOYMENT_MAX_FILE_BYTES}) == ()
    assert deployment_limit_problems({"a": DEPLOYMENT_MAX_FILE_BYTES + 1}) != ()
    many = {f"f{i}": 1 for i in range(DEPLOYMENT_MAX_FILES)}
    assert deployment_limit_problems(many) == ()
    many["otro"] = 1
    assert deployment_limit_problems(many) != ()
    # De extremo a extremo: un activo de origen de más de 25 MiB.
    worker = tmp_path / "worker"
    (worker / "src").mkdir(parents=True)
    (worker / "public").mkdir()
    (worker / "wrangler.toml").write_text("name = 'x'\n", encoding="utf-8")
    (worker / "package.json").write_text("{}\n", encoding="utf-8")
    with (worker / "public" / "grande.bin").open("wb") as handle:
        handle.truncate(DEPLOYMENT_MAX_FILE_BYTES + 1)
    before = _tree(tmp_path / "despliegue")
    code, _, err = _arm(capsys, tmp_path, worker=worker)
    assert code == 1 and "grande.bin" in err
    assert _tree(tmp_path / "despliegue") == before
    with pytest.raises(BackofficeDeploymentRejectedError):
        AssembleBackofficeDeploymentUseCase(
            FileBackofficeDeploymentDirectory(tmp_path / "paquetes", worker, tmp_path / "d2")
        ).execute((INE,))


def test_ca6_municipio_obligatorio_y_sin_paquetes(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA6. Sin `--municipio` sale con 1. Un municipio sin directorio de paquetes sale con 1 y
    pide ejecutar `paquete-evidencia`. Sin red ni LLM."""
    _packages(capsys, tmp_path)
    code, _, err = _arm(capsys, tmp_path, municipio=None)
    assert code == 1 and "--municipio" in err
    code, _, err = _arm(capsys, tmp_path, municipio="28044")
    assert code == 1 and "paquete-evidencia" in err
    assert not (tmp_path / "despliegue").exists()


def test_ca7_runbook_y_claude_md() -> None:
    """CA7. El runbook (`docs/runbook-backoffice.md`) gana la sección de despliegue con datos:
    `paquete-evidencia` → `armar-backoffice` → `npx wrangler@4.169.1 deploy` desde el directorio
    armado. Ningún workflow lo ejecuta. El comando se documenta en `CLAUDE.md`, citando solo
    esta historia y los ADR (lección de #393)."""
    runbook = (REPO / "docs" / "runbook-backoffice.md").read_text(encoding="utf-8")
    assert "armar-backoffice" in runbook and "paquete-evidencia" in runbook
    assert runbook.index("paquete-evidencia") < runbook.index(
        "armar-backoffice", runbook.index("paquete-evidencia")
    )
    assert "npx wrangler@4.169.1 deploy" in runbook
    claude = (REPO / "docs" / "comandos.md").read_text(encoding="utf-8")
    assert "armar-backoffice" in claude and "#436" in claude
    for workflow in (REPO / ".github" / "workflows").glob("*.yml"):
        assert "armar-backoffice" not in workflow.read_text(encoding="utf-8")

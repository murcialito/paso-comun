"""Ayudantes de los tests de `preparar-despliegue-backoffice` (historia #651): lo publicado
sintético de #563, los paquetes de candidatos de #393 y el Worker real (solo lectura). Todo
en `tmp_path`; ninguna ruta por defecto bajo `data/`."""

import argparse
import hashlib
import json
from pathlib import Path

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.domain import indicio_review_texts as review_texts
from tests.fixtures.backoffice.ayudantes import REPO
from tests.fixtures.backoffice.ayudantes import run as run_candidate_packages
from tests.fixtures.backoffice_indicios.generar import approved_mark, write_published

WORKER = REPO / "infra" / "revision-worker"
ENV_NAMES = ("CI", "GITHUB_ACTIONS", "GITHUB_REPOSITORY")
SENTINEL = "VALOR-SECRETO-651"


def clear_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


def ready(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lo publicado en `tmp_path/pub` y los paquetes de candidatos en `tmp_path/paquetes`;
    simula la marca vigente de los textos de indicios (la real la pone el fundador)."""
    monkeypatch.setattr(review_texts, "INDICIO_REVIEW_TEXT_VALIDATION", approved_mark())
    write_published(tmp_path / "pub")
    code, _, err = run_candidate_packages(capsys, tmp_path)
    assert code == 0, err
    capsys.readouterr()


def prepare(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    *extra: str,
    worker: Path = WORKER,
    name: str = "",
    default_options: bool = True,
) -> tuple[int, str, str]:
    """Ejecuta el comando con todas sus rutas en `tmp_path`. `name` da otro juego de
    directorios de indicios, salida y resumen (para comparar dos ejecuciones)."""
    argv = ["preparar-despliegue-backoffice"]
    if default_options:
        argv += ["--todos-los-paquetes", "--indicios-ambito"]
    argv += [
        "--publicado",
        str(tmp_path / "pub"),
        "--paquetes",
        str(tmp_path / "paquetes"),
        "--paquetes-indicios",
        str(tmp_path / f"indicios{name}"),
        "--worker",
        str(worker),
        "--salida",
        str(tmp_path / f"despliegue{name}"),
        "--resumen",
        str(tmp_path / f"resumen{name}.json"),
    ]
    args: argparse.Namespace = cli._build_parser().parse_args([*argv, *extra])
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def tree(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def valid_state(fingerprint: str) -> dict[str, object]:
    return {
        "esquema": "estado_backoffice@1",
        "commit_publico": "a" * 40,
        "huella_despliegue": fingerprint,
        "version_worker": "",
        "municipios": ["28043"],
        "municipios_indicios": ["28043"],
    }


def write_state(path: Path, document: object) -> Path:
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def fingerprint_of(out: str) -> str:
    line = next(item for item in out.splitlines() if item.startswith("huella: "))
    return line.removeprefix("huella: ")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
